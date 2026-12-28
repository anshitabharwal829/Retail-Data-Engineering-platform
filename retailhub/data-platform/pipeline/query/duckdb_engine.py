"""DuckDB over the lake's Parquet files: the local stand-in for Athena (phase B8).

    from pipeline.query.duckdb_engine import DuckDBEngine
    engine = DuckDBEngine("/data/lake")
    engine.query("SELECT sale_date, total_revenue FROM daily_sales WHERE year = 2026 AND month = 11")

Nothing is loaded: DuckDB reads the Parquet files in place, like Athena reads S3. Every processed
and analytics dataset is also a view with its catalog name (daily_sales, fact_sales, customers, …),
over `read_parquet('<folder>/**/*.parquet', hive_partitioning = true)`. A filter on a partition
column (`year`, `month`, `order_year`, …) makes DuckDB open only the matching folders: partition
pruning.

The session time zone is Asia/Kolkata, so `order_timestamp::DATE` is the shop's (Indian) date, as
in the aggregates. Timestamps are stored in UTC.
"""

import json
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from pipeline.catalog import Catalog, load_catalog
from pipeline.common.storage import SHOP_TIME_ZONE

LAKE_IN_SQL = "data/lake/"  # how the .sql files spell the lake; the engine reads it as its own lake_dir


@dataclass
class Table:
    name: str
    layer: str
    folder: Path
    partition_by: tuple[str, ...]

    @property
    def source(self) -> str:
        return f"read_parquet('{self.folder}/**/*.parquet', hive_partitioning = true)"


@dataclass
class ScanProfile:
    """What one query read, from DuckDB's profiler."""

    rows: int
    files_read: int
    files_total: int
    rows_scanned: int  # rows the scans passed on, after the filters DuckDB pushed into them
    bytes_read: int
    seconds: float


class DuckDBEngine:
    def __init__(self, lake_dir: str | Path = "data/lake", catalog: Catalog | None = None) -> None:
        self.lake_dir = Path(lake_dir)
        self.conn = duckdb.connect()  # in memory: it reads the Parquet files directly
        self.conn.execute(f"SET TimeZone = '{SHOP_TIME_ZONE}'")
        self.tables = self.find_tables(catalog or load_catalog())
        for table in self.tables:
            self.conn.execute(f'CREATE OR REPLACE VIEW "{table.name}" AS SELECT * FROM {table.source}')

    def find_tables(self, catalog: Catalog) -> list[Table]:
        """Every processed and analytics dataset that has Parquet files."""
        def folder(location: str, layer: str) -> Path:  # lake/processed/events/ -> <lake_dir>/processed/events
            return self.lake_dir / Path(location).relative_to(Path(catalog.layers[layer]).parent)

        tables = [Table(e.name, "processed", folder(e.locations["processed"], "processed"), e.partition_by)
                  for e in catalog.datasets.values() if "processed" in e.locations]
        tables += [Table(a.name, "analytics", folder(a.location, "analytics"), a.partition_by) for a in catalog.analytics.values()]
        return [t for t in tables if any(t.folder.rglob("*.parquet"))]

    def localize(self, sql: str) -> str:
        """The .sql files read 'data/lake/…': point that at this engine's lake."""
        lake = str(self.lake_dir).rstrip("/") + "/"
        return sql if lake == LAKE_IN_SQL else sql.replace(f"'{LAKE_IN_SQL}", f"'{lake}")

    def query(self, sql: str) -> list[dict[str, Any]]:
        """Run SQL and return a list of dicts."""
        result = self.conn.execute(self.localize(sql))
        if result.description is None:
            return []
        columns = [desc[0] for desc in result.description]
        return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]

    def query_df(self, sql: str) -> Any:
        """Run SQL and return a pandas DataFrame."""
        return self.conn.execute(self.localize(sql)).fetchdf()

    def profile(self, sql: str) -> ScanProfile:
        """Run SQL with DuckDB's profiler on: rows returned, files and bytes it read, time."""
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "profile.json"
            self.conn.execute("PRAGMA enable_profiling = 'json'")
            self.conn.execute(f"PRAGMA profiling_output = '{output}'")
            started = time.perf_counter()
            rows = len(self.conn.execute(self.localize(sql)).fetchall())
            seconds = time.perf_counter() - started
            self.conn.execute("PRAGMA disable_profiling")
            report = json.loads(output.read_text(encoding="utf-8"))
        files_read = files_total = rows_scanned = 0
        stack = list(report.get("operator", []))
        while stack:
            node = stack.pop()
            stack += node.get("children", [])
            info = node.get("extra_info") or {}
            if "Total Files Read" in info:
                files_read += int(info["Total Files Read"])
                scanning = str(info.get("Scanning Files", "")).split("/")
                files_total += int(scanning[1]) if len(scanning) == 2 else int(info["Total Files Read"])
                rows_scanned += int(node.get("rows_scanned", 0))
        return ScanProfile(rows, files_read, files_total, rows_scanned, int(report.get("io", {}).get("total_bytes_read", 0)), seconds)

    def close(self) -> None:
        self.conn.close()


def split_statements(text: str) -> list[tuple[str, str]]:
    """A .sql file as (comment, statement) pairs: the comment is the block of -- lines just above the statement."""
    statements, current, quote = [], [], False
    i = 0
    while i < len(text):
        char = text[i]
        if not quote and text.startswith("--", i):  # a comment runs to the end of the line
            end = text.find("\n", i)
            end = len(text) if end == -1 else end
            current.append(text[i:end])
            i = end
            continue
        if char == "'":
            quote = not quote
        if char == ";" and not quote:
            statements.append("".join(current))
            current = []
            end = text.find("\n", i)
            end = len(text) if end == -1 else end
            if text[i + 1:end].strip().startswith("--"):  # "SELECT 1; -- note": the note is this statement's
                i = end
                continue
        else:
            current.append(char)
        i += 1
    statements.append("".join(current))
    out = []
    for chunk in statements:
        lines = chunk.strip().splitlines()
        body = "\n".join(ln for ln in lines if not ln.strip().startswith("--")).strip()
        if not body:
            continue
        blocks: list[list[str]] = [[]]  # the comment blocks above the statement; the last one is its title
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("--"):
                blocks[-1].append(stripped[2:].strip())
            elif not stripped:
                blocks.append([])
            else:
                break
        title = next(("\n".join(b) for b in reversed(blocks) if b), "")
        out.append((title, body))
    return out
