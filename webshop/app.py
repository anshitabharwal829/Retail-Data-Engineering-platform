"""Flask storefront. Run: python -m webshop.app  (default http://127.0.0.1:8011)."""
from __future__ import annotations

import os
import re
import secrets
from pathlib import Path
from typing import Any

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

from ingestion.common import ConfigError, get_logger, load_env
from webshop.store import Catalog, EventLog, OrderStore

log = get_logger("webshop")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
METHODS = ["CARD", "UPI", "NETBANKING", "COD", "WALLET"]
MAX_QTY = 10


def _secret_key() -> str:
    """Stable session secret so restarts don't log shoppers out.

    Production: WEB_SECRET_KEY is required. Development: generated once and kept in data_out/.session_key."""
    key = os.getenv("WEB_SECRET_KEY", "")
    if key and key != "change_me_long_random":
        return key
    if os.getenv("SITE_ENV", "development").lower() == "production":
        raise ConfigError("WEB_SECRET_KEY must be set to a long random value when SITE_ENV=production "
                          "(generate one with: python -c \"import secrets; print(secrets.token_hex(32))\")")
    path = Path(os.getenv("WEB_SECRET_FILE", "data_out/.session_key"))
    if path.is_file():
        return path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(secrets.token_hex(32))
    path.chmod(0o600)
    return path.read_text().strip()


def create_app(config: dict[str, Any] | None = None) -> Flask:
    load_env()
    cfg = {
        "PRODUCTS_FILE": os.getenv("PRODUCTS_FILE", "datasets/products/products.json"),
        "INVENTORY_FILE": os.getenv("INVENTORY_FILE", "datasets/inventory/inventory.csv"),
        "EVENTS_FILE": os.getenv("WEB_EVENTS_FILE", "datasets/website-events/live_events.jsonl"),
        "STORE_BACKEND": os.getenv("STORE_BACKEND", "sqlite"),
        "SQLITE_PATH": os.getenv("WEBSHOP_SQLITE", "data_out/webshop.db"),
        "PAYMENT_FAIL_RATE": float(os.getenv("PAYMENT_FAIL_RATE", "0.1")),
            }
    cfg.update(config or {})
    cfg.setdefault("SECRET_KEY", _secret_key())
    app = Flask(__name__)
    app.config["SECRET_KEY"] = cfg["SECRET_KEY"]
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.getenv("SITE_ENV", "development").lower() == "production"

    catalog = Catalog(Path(cfg["PRODUCTS_FILE"]), Path(cfg["INVENTORY_FILE"]))
    store = OrderStore(cfg["STORE_BACKEND"], cfg["SQLITE_PATH"])
    events = EventLog(Path(cfg["EVENTS_FILE"]))
    app.extensions["shop"] = {"catalog": catalog, "store": store, "events": events}

    def user_id() -> Any:
        if "anon" not in session:
            session["anon"] = "anon-" + secrets.token_hex(4)
        return session.get("customer_id") or session["anon"]

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    @app.before_request
    def check_csrf() -> None:
        if request.method == "POST" and not secrets.compare_digest(
                request.form.get("csrf", ""), session.get("csrf", "x")):
            abort(400, "Invalid form token; reload the page and try again.")

    @app.context_processor
    def inject() -> dict[str, Any]:
        cart = session.get("cart", {})
        return {"csrf_token": csrf_token, "cart_count": sum(cart.values()), "categories": catalog.categories}

    def cart_lines() -> list[tuple[dict[str, Any], int]]:
        lines = []
        for pid, qty in session.get("cart", {}).items():
            p = catalog.by_id.get(int(pid))
            if p:
                lines.append((p, qty))
        return lines

    @app.get("/")
    def index() -> str:
        q = request.args.get("q", "").strip()[:80]
        category = request.args.get("category", "")
        sort = request.args.get("sort", "")
        page = request.args.get("page", 1, type=int)
        items, total = catalog.search(q, category, sort, page)
        if q:
            events.emit("search", user_id())
        else:
            events.emit("page_view", user_id())
        pages = max((total + 11) // 12, 1)
        return render_template("index.html", products=items, total=total, q=q, category=category,
                               sort=sort, page=page, pages=pages, stock_for=catalog.stock_for)

    @app.get("/product/<int:pid>")
    def product(pid: int) -> str:
        p = catalog.by_id.get(pid)
        if not p:
            abort(404)
        events.emit("page_view", user_id(), pid)
        return render_template("product.html", p=p, stock=catalog.stock_for(pid), max_qty=MAX_QTY)

    @app.post("/cart/add")
    def cart_add() -> Any:
        pid = request.form.get("product_id", type=int)
        qty = request.form.get("quantity", 1, type=int)
        p = catalog.by_id.get(pid or -1)
        if not p or qty is None or not 1 <= qty <= MAX_QTY:
            flash("Invalid product or quantity.", "error")
            return redirect(request.referrer or url_for("index"))
        stock = catalog.stock_for(pid)
        cart = session.setdefault("cart", {})
        new_qty = min(cart.get(str(pid), 0) + qty, MAX_QTY)
        if stock is not None and new_qty > stock:
            flash(f"Only {stock} of {p['product_name']} in stock.", "error")
            return redirect(request.referrer or url_for("index"))
        cart[str(pid)] = new_qty
        session.modified = True
        events.emit("add_to_cart", user_id(), pid)
        flash(f"Added {p['product_name']} to cart.", "ok")
        return redirect(url_for("cart"))

    @app.post("/cart/remove")
    def cart_remove() -> Any:
        pid = request.form.get("product_id", type=int)
        if session.get("cart", {}).pop(str(pid), None) is not None:
            session.modified = True
            events.emit("remove_from_cart", user_id(), pid)
        return redirect(url_for("cart"))

    @app.get("/cart")
    def cart() -> str:
        lines = cart_lines()
        total = round(sum(p["price"] * q for p, q in lines), 2)
        return render_template("cart.html", lines=lines, total=total)

    @app.route("/checkout", methods=["GET", "POST"])
    def checkout() -> Any:
        lines = cart_lines()
        if not lines:
            flash("Your cart is empty.", "error")
            return redirect(url_for("cart"))
        total = round(sum(p["price"] * q for p, q in lines), 2)
        form = {k: request.form.get(k, "").strip() for k in ("name", "email", "city", "method")}
        if request.method == "POST":
            errors = []
            if not 2 <= len(form["name"]) <= 100:
                errors.append("Enter your name.")
            if not EMAIL_RE.match(form["email"]) or len(form["email"]) > 190:
                errors.append("Enter a valid email.")
            if not 2 <= len(form["city"]) <= 80:
                errors.append("Enter your city.")
            if form["method"] not in METHODS:
                errors.append("Choose a payment method.")
            if errors:
                for e in errors:
                    flash(e, "error")
                return render_template("checkout.html", lines=lines, total=total, form=form, methods=METHODS), 400
            result = store.place_order(form["name"], form["email"].lower(), form["city"].title(), lines,
                                       form["method"], cfg["PAYMENT_FAIL_RATE"])
            session["customer_id"] = result["customer_id"]
            if result["paid"]:
                for p, _ in lines:
                    events.emit("purchase", result["customer_id"], p["product_id"])
                session.pop("cart", None)
            session["last_order"] = result["order_ids"]
            session["last_paid"] = result["paid"]
            return redirect(url_for("confirmation"))
        return render_template("checkout.html", lines=lines, total=total, form=form, methods=METHODS)

    @app.get("/confirmation")
    def confirmation() -> Any:
        ids = session.get("last_order")
        if not ids:
            return redirect(url_for("index"))
        rows = store.orders_for(ids)
        items = [(catalog.by_id.get(r[1], {"product_name": f"Product {r[1]}"}), r[2], r[3]) for r in rows]
        return render_template("confirmation.html", ids=ids, items=items, paid=session.get("last_paid"),
                               total=round(sum(r[3] for r in rows), 2))

    @app.errorhandler(404)
    def not_found(_e: Exception) -> Any:
        return render_template("error.html", code=404, msg="Page not found."), 404

    @app.errorhandler(400)
    def bad_request(e: Exception) -> Any:
        return render_template("error.html", code=400, msg=getattr(e, "description", "Bad request.")), 400

    return app


def main() -> int:
    try:
        app = create_app()
    except (ConfigError, FileNotFoundError, ValueError) as exc:
        log.error("%s", exc)
        return 1
    app.run(host="127.0.0.1", port=int(os.getenv("WEB_PORT", "8011")), debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
