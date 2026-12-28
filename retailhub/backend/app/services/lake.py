"""Read the data platform's Gold layer (Parquet) with DuckDB, for the admin dashboard (phase B12).

The pipeline writes data/lake/analytics/<dataset>/…/*.parquet and data/lake/logs/; this reads
them in-process. No database, no loading step: DuckDB scans the files the pipeline published,
the way Athena would scan them in S3. The files change only when the pipeline runs, so every
answer is cached for a few minutes (settings.lake_cache_seconds).

A lake that is not there yet (the pipeline has never run) is not an error: every query returns
no rows, and LakeReader.available() says why.
"""

import json
import threading
import time
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from app.config import settings

# Gold datasets: where the pipeline publishes them (pipeline/catalog/schemas.yaml)
DATASETS = {
    "daily_sales": "analytics/daily-sales",
    "monthly_sales": "analytics/monthly-sales",
    "product_performance": "analytics/product-performance",
    "customer_analysis": "analytics/customer-analysis",
    "payment_method_summary": "analytics/payment-method-summary",
    "low_stock_alerts": "analytics/low-stock-alerts",
}
PROCESSED = ("customers", "products", "orders", "payments", "inventory", "events")


class TTLCache:
    """A small in-memory cache: each value lives `seconds`, then is computed again."""

    def __init__(self, seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.seconds, self.clock = seconds, clock
        self._values: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: Any, compute: Callable[[], Any]) -> Any:
        now = self.clock()
        with self._lock:
            hit = self._values.get(key)
            if hit is not None and hit[0] > now:
                return hit[1]
        value = compute()
        with self._lock:
            self._values[key] = (now + self.seconds, value)
        return value

    def clear(self) -> None:
        with self._lock:
            self._values.clear()


def _plain(value: Any) -> Any:
    """JSON-friendly: Decimal as a number with its paise, dates as ISO text."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


class LakeReader:
    def __init__(self, lake_dir: Path, cache: TTLCache) -> None:
        self.lake_dir, self.cache = lake_dir, cache
        self.queries = 0  # how many times DuckDB actually ran (the tests check the cache with it)

    def files(self, dataset: str) -> str | None:
        """The read_parquet() glob of a Gold dataset, or None if it has no files yet."""
        folder = self.lake_dir / DATASETS[dataset]
        return f"{folder}/**/*.parquet" if folder.is_dir() and any(folder.rglob("*.parquet")) else None

    def available(self) -> tuple[bool, str | None]:
        missing = [name for name in DATASETS if self.files(name) is None]
        if len(missing) == len(DATASETS):
            return False, f"No analytics data in {self.lake_dir} yet: run the pipeline (python -m pipeline --all)."
        if missing:
            return True, f"Not built yet: {', '.join(missing)}."
        return True, None

    def query(self, dataset: str, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """Run sql with {t} standing for the dataset's files; [] when the dataset is not there."""
        source = self.files(dataset)
        if source is None:
            return []

        def run() -> list[dict[str, Any]]:
            self.queries += 1
            conn = duckdb.connect()  # one in-memory connection per query: safe in FastAPI's thread pool
            try:
                conn.execute("SET TimeZone = 'Asia/Kolkata'")
                table = f"read_parquet('{source}', hive_partitioning = true, union_by_name = true)"
                cursor = conn.execute(sql.format(t=table), list(params))
                columns = [c[0] for c in cursor.description]
                return [{c: _plain(v) for c, v in zip(columns, row, strict=True)} for row in cursor.fetchall()]
            finally:
                conn.close()

        return self.cache.get((str(self.lake_dir), dataset, sql, params), run)

    def read_json(self, relative: str) -> Any:
        """A JSON file under the lake (e.g. logs/latest_run.json), cached like the queries; None if absent."""
        path = self.lake_dir / relative

        def load() -> Any:
            return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

        stamp = path.stat().st_mtime_ns if path.is_file() else 0
        return self.cache.get((str(path), stamp), load)

    def audit(self, limit: int) -> list[dict[str, Any]]:
        """The last `limit` audit records, newest first."""
        path = self.lake_dir / "logs" / "audit.jsonl"
        if not path.is_file():
            return []
        stamp = path.stat().st_mtime_ns

        def load() -> list[dict[str, Any]]:
            lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
            return [json.loads(line) for line in reversed(lines[-limit:])]

        return self.cache.get((str(path), stamp, limit), load)

    def rejections(self) -> list[dict[str, Any]]:
        """Per processed dataset: its current build's reconciliation and rejects by rule."""
        out = []
        for name in PROCESSED:
            manifests = sorted((self.lake_dir / "processed" / name).glob("**/_manifest.json"))
            if not manifests:
                continue
            manifest = json.loads(manifests[-1].read_text(encoding="utf-8"))
            r = manifest.get("reconciliation", {})
            out.append({"dataset": name, "input": r.get("input_rows", 0), "valid": r.get("valid_rows", 0),
                        "rejected": r.get("rejected_rows", 0), "duplicates": r.get("duplicates_removed", 0),
                        "by_rule": dict(sorted(manifest.get("rule_counts", {}).items(), key=lambda kv: -kv[1]))})
        return out


_cache = TTLCache(settings.lake_cache_seconds)


def get_lake() -> LakeReader:
    """FastAPI dependency (the tests override it with a reader of their own lake)."""
    return LakeReader(Path(settings.lake_dir), _cache)
