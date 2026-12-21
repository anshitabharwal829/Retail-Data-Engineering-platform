"""FastAPI backend for the dashboard.

Run:  uvicorn backend.main:app --port 8013
Reads the generated datasets (DATASETS_DIR, default ./datasets), applies the revenue rules in
backend/analytics.py and serves JSON to the React frontend.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from backend import analytics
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


def create_app(datasets_dir: Path | None = None) -> FastAPI:
    load_env()
    store = DataStore(datasets_dir or Path(os.getenv("DATASETS_DIR", "datasets")))
    app = FastAPI(title="Retail Dashboard API")
    origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in origins],
                       allow_methods=["GET"], allow_headers=["*"])

    def load() -> tuple[list[analytics.Order], dict[str, int]]:
        try:
            return store.get()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/filters")
    def filters() -> dict[str, Any]:
        orders, _ = load()
        return analytics.available(orders)

    @app.get("/api/dashboard")
    def dashboard(year: int = Query(..., ge=1990, le=2100), country: str | None = Query(None, max_length=60)) -> dict[str, Any]:
        orders, quality = load()
        avail = analytics.available(orders)
        if year not in avail["years"]:
            raise HTTPException(status_code=404, detail=f"No data for year {year}. Available: {avail['years']}")
        if country and country != "All" and country not in avail["countries"]:
            raise HTTPException(status_code=404, detail=f"Unknown country {country!r}")
        data = analytics.build_dashboard(orders, year, None if country in (None, "All") else country)
        data["quality"] = quality
        return data

    return app


app = create_app()
