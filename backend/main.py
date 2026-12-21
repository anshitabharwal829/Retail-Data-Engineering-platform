"""FastAPI backend for the dashboard.

Run:  ./run.sh  (or uvicorn backend.main:app --port 8013). One port serves the API, Swagger, the shop and the dashboard.
Reads the generated datasets (DATASETS_DIR, default ./datasets), applies the revenue rules in
backend/analytics.py and serves JSON to the React frontend.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend import analytics
from backend.security import SecurityMiddleware, configure_logging
from ingestion.common import get_logger, load_env
from ingestion.file_ingestion import read_records

log = get_logger("backend")


class DataStore:
    """Loads and caches the prepared orders; reloads when a source file changes."""

    def __init__(self, datasets_dir: Path) -> None:
        self.dir = datasets_dir
        self._files = {
            "customers": datasets_dir / "customers" / "customers.csv",
            "products": datasets_dir / "products" / "products.json",
            "orders": datasets_dir / "orders" / "orders.csv",
        }
        self._stamp: tuple[float, ...] | None = None
        self._orders: list[analytics.Order] = []
        self._quality: dict[str, int] = {}

    def get(self) -> tuple[list[analytics.Order], dict[str, int]]:
        missing = [str(p) for p in self._files.values() if not p.is_file()]
        if missing:
            raise FileNotFoundError(
                f"Missing dataset files: {', '.join(missing)}. Run: python -m datasets.generate_data")
        stamp = tuple(p.stat().st_mtime for p in self._files.values())
        if stamp != self._stamp:
            log.info("loading datasets from %s", self.dir)
            self._orders, self._quality = analytics.prepare_orders(
                read_records(self._files["customers"]),
                read_records(self._files["products"]),
                read_records(self._files["orders"]),
            )
            self._stamp = stamp
            log.info("prepared %d valid orders; quality=%s", len(self._orders), self._quality)
        return self._orders, self._quality


class SiteProduct(BaseModel):
    product_id: int
    product_name: str
    category: str
    price: float


class SiteInfo(BaseModel):
    products: int
    categories: list[str]
    orders: int = Field(description="Valid revenue orders in the dataset")
    countries: int
    total_sales: float
    featured: list[SiteProduct] = Field(description="One active product per category (first 4)")


class Health(BaseModel):
    status: str = Field(description="ok | degraded (process is up but dataset files are missing)", examples=["ok"])
    version: str
    uptime_seconds: float
    datasets_ok: bool
    missing: list[str] = Field(default_factory=list, description="Dataset files that are not present")


class Filters(BaseModel):
    years: list[int] = Field(examples=[[2023, 2024]])
    countries: list[str] = Field(examples=[["Germany", "India", "USA"]])


class Kpi(BaseModel):
    key: str = Field(examples=["sales"])
    label: str = Field(examples=["Sales"])
    value: float
    prior: float | None = Field(None, description="Same metric for the previous year (null if no data)")
    delta: float | None = Field(None, description="% change vs prior year")
    series: list[float] = Field(description="12 monthly values (Jan-Dec)")
    format: str = Field(description="money | number | decimal", examples=["money"])


class NamedValue(BaseModel):
    name: str
    value: float


class Month(BaseModel):
    month: str = Field(description="Month letter, J F M ...")
    sales: float
    quantity: float
    orders: float


class CountrySales(BaseModel):
    country: str
    sales: float
    share: float = Field(description="% share among the top-5 countries")


class Dashboard(BaseModel):
    empty: bool = Field(description="True when the filter matches no orders")
    kpis: list[Kpi]
    categories: list[NamedValue] = Field(description="Sales by product category, highest first")
    months: list[Month] = []
    segments: list[NamedValue] = Field(description="Sales by customer segment")
    quarters: list[NamedValue] = Field(description="Sales per quarter Q1-Q4")
    countries: list[CountrySales] = Field(description="Top 5 countries by sales")
    quality: dict[str, int] = Field(default_factory=dict,
                                    description="Counts of records dropped/fixed while preparing orders")


DESCRIPTION = """
Analytics API behind the React dashboard. Numbers are computed from the generated datasets
(customers, products, orders) using the revenue rules in `backend/analytics.py`.

**Suggested order to try the endpoints**
1. `GET /api/health` - service is up
2. `GET /api/filters` - valid `year` and `country` values
3. `GET /api/dashboard` - pass a year (and optionally a country) from step 2

Errors: `404` unknown year/country, `503` dataset files missing (run `python -m datasets.generate_data`).
"""

TAGS = [
    {"name": "0. Site", "description": "Content for the public home page"},
    {"name": "1. System", "description": "Liveness (/api/health) and readiness (/api/ready) checks"},
    {"name": "2. Filters", "description": "Values accepted by the dashboard filters"},
    {"name": "3. Dashboard", "description": "KPIs and breakdowns for one year"},
]


VERSION = "1.0.0"


def create_app(datasets_dir: Path | None = None, mount_site: bool = False) -> FastAPI:
    load_env()
    configure_logging()
    started = time.monotonic()
    store = DataStore(datasets_dir or Path(os.getenv("DATASETS_DIR", "datasets")))
    app = FastAPI(title="Retail Dashboard API", version=VERSION, description=DESCRIPTION,
                  openapi_tags=TAGS, docs_url="/docs", redoc_url="/redoc",
                  swagger_ui_parameters={"docExpansion": "list", "tryItOutEnabled": True,
                                         "displayRequestDuration": True})
    origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in origins],
                       allow_methods=["GET"], allow_headers=["*"])

    app.add_middleware(SecurityMiddleware)

    def load() -> tuple[list[analytics.Order], dict[str, int]]:
        try:
            return store.get()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    def dataset_state() -> tuple[bool, list[str]]:
        missing = [str(p) for p in store._files.values() if not p.is_file()]
        return not missing, missing

    @app.get("/api/health", response_model=Health, tags=["1. System"],
             summary="Liveness check (always 200 while the process is up)")
    def health() -> dict[str, Any]:
        ok, missing = dataset_state()
        return {"status": "ok" if ok else "degraded", "version": VERSION,
                "uptime_seconds": round(time.monotonic() - started, 1), "datasets_ok": ok, "missing": missing}

    @app.get("/api/ready", response_model=Health, tags=["1. System"],
             summary="Readiness check (503 if datasets are missing)",
             responses={503: {"description": "Dataset files missing"}})
    def ready() -> dict[str, Any]:
        ok, missing = dataset_state()
        if not ok:
            raise HTTPException(status_code=503, detail=f"Missing dataset files: {', '.join(missing)}")
        return health()

    @app.get("/api/site", response_model=SiteInfo, tags=["0. Site"],
             summary="Home page content (stats + featured products)",
             responses={503: {"description": "Dataset files missing"}})
    def site() -> dict[str, Any]:
        orders, _ = load()
        products = [p for p in read_records(store._files["products"]) if p.get("active")]
        cats = sorted({p["category"] for p in products})
        featured, seen = [], set()
        for p in products:
            if p["category"] not in seen and len(featured) < 4:
                seen.add(p["category"])
                featured.append({k: p[k] for k in ("product_id", "product_name", "category", "price")})
        return {"products": len(products), "categories": cats, "orders": len(orders),
                "countries": len({o.country for o in orders}),
                "total_sales": round(sum(o.amount for o in orders), 2), "featured": featured}

    @app.get("/api/filters", response_model=Filters, tags=["2. Filters"],
             summary="List available years and countries",
             responses={503: {"description": "Dataset files missing"}})
    def filters() -> dict[str, Any]:
        orders, _ = load()
        return analytics.available(orders)

    @app.get("/api/dashboard", response_model=Dashboard, tags=["3. Dashboard"],
             summary="Dashboard data for a year (optional country)",
             responses={404: {"description": "Unknown year or country"},
                        503: {"description": "Dataset files missing"}})
    def dashboard(
        year: int = Query(..., ge=1990, le=2100, description="Year from /api/filters", examples=[2024]),
        country: str | None = Query(None, max_length=60, description="Country from /api/filters; omit or 'All'"),
    ) -> dict[str, Any]:
        orders, quality = load()
        avail = analytics.available(orders)
        if year not in avail["years"]:
            raise HTTPException(status_code=404, detail=f"No data for year {year}. Available: {avail['years']}")
        if country and country != "All" and country not in avail["countries"]:
            raise HTTPException(status_code=404, detail=f"Unknown country {country!r}")
        data = analytics.build_dashboard(orders, year, None if country in (None, "All") else country)
        data["quality"] = quality
        return data

    if mount_site:
        _mount_site(app)
    return app


def _mount_site(app: FastAPI) -> None:
    """One address: /api + /docs (this app), /store (Flask shop), / (React dashboard build).

    Order matters: the "/" static mount is a catch-all and must be registered last."""
    from a2wsgi import WSGIMiddleware
    from fastapi.staticfiles import StaticFiles

    from webshop.app import create_app as create_shop

    app.mount("/store", WSGIMiddleware(create_shop()), name="store")
    dist = Path(os.getenv("FRONTEND_DIST", "frontend/dist"))
    if (dist / "index.html").is_file():
        from fastapi.responses import FileResponse

        @app.get("/dashboard", include_in_schema=False)
        @app.get("/dashboard/", include_in_schema=False)
        @app.get("/how-it-works/", include_in_schema=False)
        @app.get("/how-it-works", include_in_schema=False)
        def spa_page() -> FileResponse:  # client-side routes of the React site
            return FileResponse(dist / "index.html")

        app.mount("/", StaticFiles(directory=dist, html=True), name="site")
    else:
        log.warning("frontend build not found at %s; run: cd frontend && npm run build", dist)


_site: FastAPI | None = None


def __getattr__(name: str) -> FastAPI:
    """`uvicorn backend.main:app` builds the full site lazily, so merely importing this module
    (tests, tooling, a fresh checkout without datasets) never needs the dataset files."""
    global _site
    if name == "app":
        if _site is None:
            _site = create_app(mount_site=True)
        return _site
    raise AttributeError(name)
