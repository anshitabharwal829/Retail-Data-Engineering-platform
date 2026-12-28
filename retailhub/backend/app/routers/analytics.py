"""The data platform's numbers, for the admin dashboard (phase B12). Admin only.

Everything here is read from the lake's Gold Parquet files with DuckDB (app/services/lake.py),
not from MySQL: it shows what the pipeline built, as of its last run. Revenue follows the
pipeline's rule R14 (PLACED, SHIPPED and DELIVERED orders). Amounts are ₹, as numbers with paise.

When the lake has no data yet, the list endpoints return [] with the header
X-Lake-Status: <why>, and /pipeline/status returns {"available": false, "message": …}.
"""

from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.dependencies import require_roles
from app.models import User, UserRole
from app.services.lake import LakeReader, get_lake

router = APIRouter(prefix="/api/v1/analytics", tags=["admin: data platform"])
Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
Lake = Annotated[LakeReader, Depends(get_lake)]
MAX_RANGE_DAYS = 366


def _status(response: Response, lake: LakeReader) -> None:
    available, message = lake.available()
    if message:
        response.headers["X-Lake-Status"] = message
    response.headers["X-Lake-Available"] = "true" if available else "false"


@router.get("/revenue/daily")
def revenue_daily(response: Response, lake: Lake, _: Admin, start_date: date | None = None, end_date: date | None = None,
                  days: Annotated[int, Query(ge=1, le=MAX_RANGE_DAYS)] = 30) -> list[dict]:
    """Revenue per IST day. Default: the `days` (30) days up to the newest day in the data (the lake is as of its last run)."""
    _status(response, lake)
    if end_date is None:
        newest = lake.query("daily_sales", "SELECT max(sale_date) AS d FROM {t}")
        end_date = date.fromisoformat(newest[0]["d"]) if newest and newest[0]["d"] else date.today()
    start_date = start_date or end_date - timedelta(days=days - 1)
    if start_date > end_date:
        raise HTTPException(422, "start_date is after end_date.")
    if (end_date - start_date).days >= MAX_RANGE_DAYS:
        raise HTTPException(422, f"Choose at most {MAX_RANGE_DAYS} days.")
    return lake.query(
        "daily_sales",
        "SELECT sale_date AS date, total_revenue AS revenue, total_orders AS orders, total_items_sold AS items, "
        "avg_order_value FROM {t} WHERE sale_date BETWEEN ? AND ? ORDER BY sale_date",
        (start_date, end_date),
    )


@router.get("/revenue/monthly")
def revenue_monthly(response: Response, lake: Lake, _: Admin) -> list[dict]:
    _status(response, lake)
    return lake.query(
        "monthly_sales",
        "SELECT sale_year AS year, sale_month AS month, total_revenue AS revenue, total_orders AS orders, "
        "total_items_sold AS items, avg_order_value, revenue_growth_pct AS growth_pct FROM {t} ORDER BY sale_year, sale_month",
    )


@router.get("/products/top")
def top_products(response: Response, lake: Lake, _: Admin, limit: Annotated[int, Query(ge=1, le=50)] = 10,
                 by: Literal["revenue", "quantity"] = "revenue") -> list[dict]:
    _status(response, lake)
    order = "total_revenue DESC" if by == "revenue" else "total_quantity_sold DESC"
    return lake.query(
        "product_performance",
        "SELECT product_id, product_name, category, total_revenue AS revenue, total_quantity_sold AS quantity, order_count "
        f"FROM {{t}} ORDER BY {order}, product_id LIMIT ?",
        (limit,),
    )


@router.get("/customers/top")
def top_customers(response: Response, lake: Lake, _: Admin, limit: Annotated[int, Query(ge=1, le=50)] = 10) -> list[dict]:
    """By total spend (no email addresses: id, name and city only)."""
    _status(response, lake)
    return lake.query(
        "customer_analysis",
        "SELECT customer_id, customer_name, city, total_revenue AS total_spend, order_count, avg_order_value, last_order_date "
        "FROM {t} ORDER BY total_revenue DESC, customer_id LIMIT ?",
        (limit,),
    )


@router.get("/payments/summary")
def payments_summary(response: Response, lake: Lake, _: Admin) -> dict[str, Any]:
    """Every payment attempt (not revenue). Rates are fractions: 0.9173 = 91.73 %."""
    _status(response, lake)
    methods = lake.query(
        "payment_method_summary",
        "SELECT payment_method AS method, total_count AS total, successful_count AS successful, failed_count AS failed, "
        "success_rate, CASE WHEN total_count > 0 THEN failed_count / total_count END AS failure_rate, total_amount AS amount "
        "FROM {t} ORDER BY total_count DESC, payment_method",
    )
    total = sum(m["total"] for m in methods)
    successful = sum(m["successful"] for m in methods)
    failed = sum(m["failed"] for m in methods)
    return {"total": total, "successful": successful, "failed": failed,
            "success_rate": successful / total if total else None, "failure_rate": failed / total if total else None,
            "by_method": methods}


@router.get("/inventory/alerts")
def inventory_alerts(response: Response, lake: Lake, _: Admin) -> list[dict]:
    """Variants at or below the reorder threshold, most urgent (emptiest) first."""
    _status(response, lake)
    return lake.query(
        "low_stock_alerts",
        "SELECT product_id, variant_id, sku, product_name, category, warehouse_id, stock_quantity, alert_level "
        "FROM {t} ORDER BY stock_quantity, alert_level, product_id, warehouse_id",
    )


def _run_summary(record: dict[str, Any]) -> dict[str, Any]:
    stages = {s["stage"]: s for s in record.get("stages", [])}
    cleaning = [d for d in stages.get("cleaning", {}).get("datasets", {}).values() if "input" in d]
    checks = [c for s in record.get("stages", []) for c in s.get("checks", [])]
    revenue = record.get("total_revenue")
    return {
        "run_id": record.get("run_id"), "status": record.get("status"), "mode": record.get("mode", "full"),
        "from_stage": record.get("from_stage"), "started_at": record.get("started_at"), "finished_at": record.get("finished_at"),
        "duration": record.get("duration_seconds"), "revenue": float(revenue) if revenue is not None else None,
        "records_processed": sum(d["input"] for d in cleaning), "rejected": sum(d["rejected"] for d in cleaning),
        "duplicates": sum(d["duplicates"] for d in cleaning),
        "checks_passed": sum(bool(c["passed"]) for c in checks), "checks_total": len(checks),
        "warnings": [c["name"] for c in checks if not c["passed"] and c["severity"] == "warning"],
        "error": record.get("error"),
    }


@router.get("/pipeline/status")
def pipeline_status(lake: Lake, _: Admin) -> dict[str, Any]:
    """The last pipeline run, from logs/latest_run.json."""
    record = lake.read_json("logs/latest_run.json")
    if record is None:
        return {"available": False, "message": "The pipeline has not run yet: python -m pipeline --all"}
    return {"available": True, **_run_summary(record)}


@router.get("/pipeline/runs")
def pipeline_runs(lake: Lake, _: Admin, limit: Annotated[int, Query(ge=1, le=100)] = 10) -> list[dict]:
    """The last runs from logs/audit.jsonl, newest first, each with its stages."""
    runs = []
    for record in lake.audit(limit):
        stages = [{"stage": s["stage"], "status": s["status"], "duration": s.get("duration_seconds"), "datasets": s.get("datasets", {}),
                   "checks_passed": sum(bool(c["passed"]) for c in s.get("checks", [])), "checks_total": len(s.get("checks", []))}
                  for s in record.get("stages", [])]
        runs.append({**_run_summary(record), "stages": stages})
    return runs


@router.get("/pipeline/rejections")
def pipeline_rejections(lake: Lake, _: Admin) -> list[dict]:
    """Per dataset, the current processed build's rows in and out, and rejects by rule (most common first)."""
    return lake.rejections()
