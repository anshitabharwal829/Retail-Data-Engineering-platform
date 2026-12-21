"""Local mock products API (FastAPI) with pagination and optional failure injection.

Run: uvicorn ingestion.mock_api:app --port 8012
Env: PRODUCTS_FILE (default datasets/products/products.json), MOCK_API_FAIL_EVERY (fail every Nth request with 503).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query

app = FastAPI(title="Mock Retail Products API")
_counter = {"n": 0}


def _load() -> list[dict]:
    path = Path(os.getenv("PRODUCTS_FILE", "datasets/products/products.json"))
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/products")
def products(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=500)) -> dict:
    _counter["n"] += 1
    every = int(os.getenv("MOCK_API_FAIL_EVERY", "0"))
    if every and _counter["n"] % every == 0:
        raise HTTPException(status_code=503, detail="simulated transient failure")
    items = _load()
    start = (page - 1) * page_size
    chunk = items[start:start + page_size]
    return {"page": page, "page_size": page_size, "total": len(items),
            "has_next": start + page_size < len(items), "items": chunk}


@app.get("/")
def root() -> dict:
    return {"service": "mock retail products API", "endpoints": ["/products?page=1&page_size=50", "/docs"]}
