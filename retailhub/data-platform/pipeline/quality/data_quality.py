"""Data-quality checks run after each pipeline stage (phase B10).

    from pipeline.quality.data_quality import run_checks
    results = run_checks("cleaning", lake_dir)        # or "transformation", "aggregation", or None for all

Each check reads the published Parquet with DuckDB, a different engine from Spark, which wrote it,
and returns a CheckResult(passed, message, details). Its severity says what a failure means:

    error     the data is wrong: the pipeline stops (a later stage would only spread the problem)
    warning   worth a look, not wrong: logged and recorded, and the pipeline goes on

The cleaning and Gold jobs already check their own counts before they publish. These checks are
the second line: they look at what was published, as a reader would see it, and they apply the
same rules a second time (allowed values, unique keys, references, the time window, sums).
"""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from pipeline.catalog import Catalog, load_catalog
from pipeline.common.cleaning_rules import EARLIEST
from pipeline.common.revenue import REVENUE_STATUSES
from pipeline.query.duckdb_engine import DuckDBEngine

STAGES = ("cleaning", "transformation", "aggregation")
SEVERITIES = ("error", "warning")
REJECT_RATE_WARNING = 0.05  # more than 5 % of a dataset's rows rejected: the source may have changed
PROCESSED = ("customers", "products", "orders", "payments", "inventory", "events")


@dataclass
class CheckResult:
    name: str
    stage: str
    severity: str
    passed: bool
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Context:
    lake_dir: Path
    engine: DuckDBEngine
    catalog: Catalog
    now: datetime

    def one(self, sql: str) -> Any:
        row = self.engine.conn.execute(sql).fetchone()
        return row[0] if row else None

    def rows(self, sql: str) -> list[dict[str, Any]]:
        return self.engine.query(sql)

    def has(self, table: str) -> bool:
        return any(t.name == table for t in self.engine.tables)


Outcome = tuple[bool, str, dict[str, Any]]


class DataQualityCheck:
    def __init__(self, name: str, severity: str, stage: str, check: Callable[[Context], Outcome], tables: tuple[str, ...] = ()) -> None:
        """severity: 'error' (fail the pipeline) or 'warning' (log and continue)"""
        if severity not in SEVERITIES or stage not in STAGES:
            raise ValueError(f"{name}: severity must be one of {SEVERITIES} and stage one of {STAGES}")
        self.name, self.severity, self.stage, self.check, self.tables = name, severity, stage, check, tables

    def run(self, context: Context) -> CheckResult:
        missing = [t for t in self.tables if not context.has(t)]
        if missing:
            return CheckResult(self.name, self.stage, self.severity, False, f"no data to check: {', '.join(missing)} not found")
        try:
            passed, message, details = self.check(context)
        except duckdb.Error as error:
            passed, message, details = False, f"the check could not run: {str(error).splitlines()[0]}", {}
        return CheckResult(self.name, self.stage, self.severity, passed, message, details)


CHECKS: list[DataQualityCheck] = []


def check(name: str, severity: str, stage: str, *tables: str) -> Callable[[Callable[[Context], Outcome]], Callable[[Context], Outcome]]:
    def register(fn: Callable[[Context], Outcome]) -> Callable[[Context], Outcome]:
        CHECKS.append(DataQualityCheck(name, severity, stage, fn, tables))
        return fn
    return register


def quoted(values: tuple[str, ...] | list[str]) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in values)


# ── After cleaning ──────────────────────────────────────────────────────────────────────────

@check("required_fields_not_null", "error", "cleaning", *PROCESSED)
def required_fields(c: Context) -> Outcome:
    """Every column the catalog marks NOT NULL has a value in processed data."""
    nulls: dict[str, int] = {}
    for name in PROCESSED:
        required = [col.name for col in c.catalog.dataset(name).columns if not col.nullable]
        counts = c.rows(f"SELECT {', '.join(f'count(*) FILTER (WHERE {col} IS NULL) AS {col}' for col in required)} FROM {name}")[0]
        nulls.update({f"{name}.{col}": n for col, n in counts.items() if n})
    return not nulls, f"{sum(nulls.values()):,} NULLs in required columns" if nulls else "no NULLs in required columns", {"nulls": nulls}


def allowed_values(c: Context, table: str, column: str) -> Outcome:
    entry = c.catalog.dataset(table).column(column)
    allowed = list(entry.allowed or []) if entry else []
    bad = c.rows(f"SELECT {column} AS value, count(*) AS n FROM {table} WHERE {column} IS NULL OR {column} NOT IN ({quoted(allowed)}) "
                 "GROUP BY ALL ORDER BY n DESC")
    message = f"{sum(r['n'] for r in bad):,} rows with a {column} not in {', '.join(allowed)}" if bad else f"every {column} is allowed"
    return not bad, message, {"not_allowed": {str(r["value"]): r["n"] for r in bad}}


@check("order_status_allowed", "error", "cleaning", "orders")
def order_status(c: Context) -> Outcome:
    return allowed_values(c, "orders", "order_status")


@check("payment_status_allowed", "error", "cleaning", "payments")
def payment_status(c: Context) -> Outcome:
    return allowed_values(c, "payments", "payment_status")


@check("unique_business_keys", "error", "cleaning", *PROCESSED)
def unique_keys(c: Context) -> Outcome:
    duplicated = {}
    for name in PROCESSED:
        key = ", ".join(c.catalog.dataset(name).business_key)
        n = c.one(f"SELECT count(*) FROM (SELECT {key} FROM {name} GROUP BY ALL HAVING count(*) > 1)")
        if n:
            duplicated[name] = n
    message = f"duplicate business keys in {', '.join(duplicated)}" if duplicated else "every business key is unique"
    return not duplicated, message, {"duplicated_keys": duplicated}


@check("order_timestamp_in_range", "error", "cleaning", "orders")
def order_time_window(c: Context) -> Outcome:
    """R07 again: no order before 2025-01-01 or after the run."""
    start, end = EARLIEST.strftime("%Y-%m-%d %H:%M:%S"), c.now.strftime("%Y-%m-%d %H:%M:%S")
    outside = f"order_timestamp < TIMESTAMPTZ '{start}+00' OR order_timestamp > TIMESTAMPTZ '{end}+00'"
    row = c.rows(f"SELECT count(*) FILTER (WHERE {outside}) AS bad, min(order_timestamp) AS first, "
                 "max(order_timestamp) AS last FROM orders")[0]
    details = {"outside": row["bad"], "first": str(row["first"]), "last": str(row["last"]), "window": [start, end]}
    message = f"{row['bad']:,} orders outside {start[:10]} … now" if row["bad"] else "every order is inside the window"
    return row["bad"] == 0, message, details


def references(c: Context, table: str, column: str, target: str, target_column: str) -> Outcome:
    missing = c.rows(f"SELECT DISTINCT t.{column} AS key FROM {table} t ANTI JOIN {target} r ON t.{column} = r.{target_column} "
                     f"WHERE t.{column} IS NOT NULL ORDER BY 1 LIMIT 20")
    total = c.one(f"SELECT count(DISTINCT t.{column}) FROM {table} t ANTI JOIN {target} r ON t.{column} = r.{target_column}")
    message = f"{total:,} {column}s in {table} not in {target}" if total else f"every {table}.{column} is in {target}"
    return not total, message, {"missing": total, "examples": [r["key"] for r in missing]}


@check("orders_reference_customers", "error", "cleaning", "orders", "customers")
def orders_customers(c: Context) -> Outcome:
    return references(c, "orders", "customer_id", "customers", "customer_id")


@check("orders_reference_products", "error", "cleaning", "orders", "products")
def orders_products(c: Context) -> Outcome:
    return references(c, "orders", "product_id", "products", "product_id")


@check("payments_reference_orders", "error", "cleaning", "payments", "orders")
def payments_orders(c: Context) -> Outcome:
    return references(c, "payments", "order_id", "orders", "order_id")


@check("reject_rate_below_5_percent", "warning", "cleaning")
def reject_rate(c: Context) -> Outcome:
    """Many rejects is not an error in the data that was kept, but it can mean the source changed."""
    rates = {}
    for name in PROCESSED:
        manifests = sorted((c.lake_dir / "processed" / name).rglob("_manifest.json"))
        if not manifests:
            continue
        reconciliation = json.loads(manifests[-1].read_text(encoding="utf-8")).get("reconciliation", {})
        rows_in = reconciliation.get("input_rows") or 0
        if rows_in:
            rates[name] = round(reconciliation.get("rejected_rows", 0) / rows_in, 4)
    high = {k: v for k, v in rates.items() if v > REJECT_RATE_WARNING}
    message = (f"more than {REJECT_RATE_WARNING:.0%} rejected: " + ", ".join(f"{k} {v:.1%}" for k, v in high.items())) if high \
        else f"every dataset under {REJECT_RATE_WARNING:.0%} rejected"
    return not high, message, {"reject_rates": rates}


# ── After transformation ────────────────────────────────────────────────────────────────────

@check("enriched_rows_equal_orders", "error", "transformation", "enriched_orders", "orders")
def enriched_rows(c: Context) -> Outcome:
    enriched, orders = c.one("SELECT count(*) FROM enriched_orders"), c.one("SELECT count(*) FROM orders")
    return enriched == orders, f"enriched_orders {enriched:,} rows, processed orders {orders:,}", {"enriched": enriched, "orders": orders}


@check("fact_keys_reference_dimensions", "error", "transformation", "fact_sales", "dim_customer", "dim_product", "dim_date")
def fact_keys(c: Context) -> Outcome:
    missing = {}
    for key, dim in (("customer_key", "dim_customer"), ("product_key", "dim_product"), ("date_key", "dim_date")):
        missing[key] = c.one(f"SELECT count(*) FROM fact_sales f ANTI JOIN {dim} d USING ({key})")
    bad = {k: v for k, v in missing.items() if v}
    return not bad, (f"fact rows with unknown keys: {bad}" if bad else "every fact key is in its dimension"), {"missing": missing}


@check("fact_measures_not_null", "error", "transformation", "fact_sales")
def fact_measures(c: Context) -> Outcome:
    row = c.rows("SELECT count(*) FILTER (WHERE quantity IS NULL) AS quantity, count(*) FILTER (WHERE line_total IS NULL) AS line_total, "
                 "count(*) FILTER (WHERE unit_price IS NULL) AS unit_price FROM fact_sales")[0]
    bad = {k: v for k, v in row.items() if v}
    return not bad, (f"NULL measures in fact_sales: {bad}" if bad else "no NULL measures in fact_sales"), {"nulls": row}


@check("no_orphan_order_lines", "warning", "transformation", "enriched_orders")
def orphans(c: Context) -> Outcome:
    """Kept as Unknown (B6), so not an error; but each one is revenue without a customer or product."""
    row = c.rows("SELECT count(*) FILTER (WHERE NOT customer_found) AS customers, count(*) FILTER (WHERE NOT product_found) AS products "
                 "FROM enriched_orders")[0]
    found = row["customers"] + row["products"]
    return not found, (f"orphan order lines: {row}" if found else "every order line found its customer and product"), {"orphans": row}


# ── After aggregation ───────────────────────────────────────────────────────────────────────

@check("daily_revenue_sums_to_monthly", "error", "aggregation", "daily_sales", "monthly_sales")
def daily_to_monthly(c: Context) -> Outcome:
    bad = c.rows("WITH d AS (SELECT year(sale_date) AS y, month(sale_date) AS m, sum(total_revenue) AS daily "
                 "FROM daily_sales GROUP BY ALL) "
                 "SELECT coalesce(d.y, s.sale_year) AS y, coalesce(d.m, s.sale_month) AS m, d.daily, s.total_revenue AS monthly "
                 "FROM d FULL JOIN monthly_sales s ON d.y = s.sale_year AND d.m = s.sale_month "
                 "WHERE d.daily IS DISTINCT FROM s.total_revenue ORDER BY 1, 2")
    return not bad, (f"{len(bad)} months where days and month differ" if bad else "every month equals the sum of its days, to the paisa"), \
        {"mismatched": [{k: str(v) for k, v in r.items()} for r in bad]}


@check("monthly_revenue_sums_to_total", "error", "aggregation", "monthly_sales", "enriched_orders")
def monthly_to_total(c: Context) -> Outcome:
    monthly = c.one("SELECT coalesce(sum(total_revenue), 0) FROM monthly_sales")
    total = c.one(f"SELECT coalesce(sum(line_total), 0) FROM enriched_orders WHERE order_status IN ({quoted(REVENUE_STATUSES)})")
    return monthly == total, f"months ₹{monthly:,.2f}, enriched orders (R14) ₹{total:,.2f}", {"monthly": str(monthly), "total": str(total)}


@check("no_negative_revenue", "error", "aggregation", "daily_sales", "monthly_sales", "product_performance", "customer_analysis")
def no_negative(c: Context) -> Outcome:
    negative = {t: c.one(f"SELECT count(*) FROM {t} WHERE total_revenue < 0")
                for t in ("daily_sales", "monthly_sales", "product_performance", "customer_analysis")}
    bad = {k: v for k, v in negative.items() if v}
    return not bad, (f"negative revenue in {bad}" if bad else "no negative revenue in any aggregate"), {"negative_rows": negative}


@check("payment_success_rate_between_0_and_1", "error", "aggregation", "payment_analysis", "payment_method_summary")
def success_rates(c: Context) -> Outcome:
    bad = {t: c.one(f"SELECT count(*) FROM {t} WHERE success_rate < 0 OR success_rate > 1")
           for t in ("payment_analysis", "payment_method_summary")}
    wrong = {k: v for k, v in bad.items() if v}
    return not wrong, (f"rates outside 0…1: {wrong}" if wrong else "every success rate is between 0 and 1"), {"outside": bad}


@check("daily_sales_has_no_gaps", "warning", "aggregation", "daily_sales")
def no_gaps(c: Context) -> Outcome:
    """A day without a single sale inside the period usually means data did not arrive."""
    row = c.rows("SELECT min(sale_date) AS first, max(sale_date) AS last, count(*) AS days FROM daily_sales")[0]
    expected = (row["last"] - row["first"]).days + 1 if row["first"] else 0
    missing = c.rows("SELECT d::DATE AS day FROM range((SELECT min(sale_date) FROM daily_sales), (SELECT max(sale_date) FROM daily_sales) "
                     "+ INTERVAL 1 DAY, INTERVAL 1 DAY) t(d) ANTI JOIN daily_sales s ON s.sale_date = d::DATE ORDER BY 1 LIMIT 20") \
        if row["first"] else []
    gaps = expected - row["days"]
    return gaps == 0, (f"{gaps} days without sales between {row['first']} and {row['last']}" if gaps else
                       f"a row for every day from {row['first']} to {row['last']}"), \
        {"missing_days": gaps, "examples": [str(r["day"]) for r in missing]}


def run_checks(stage: str | None, lake_dir: Path, catalog: Catalog | None = None, now: datetime | None = None,
               checks: list[DataQualityCheck] | None = None) -> list[CheckResult]:
    """Run the checks of one stage (or every stage) on the published lake."""
    engine = DuckDBEngine(lake_dir, catalog)
    context = Context(lake_dir, engine, catalog or load_catalog(), now or datetime.now(UTC))
    try:
        return [c.run(context) for c in (checks or CHECKS) if stage is None or c.stage == stage]
    finally:
        engine.close()


def failed_errors(results: list[CheckResult]) -> list[CheckResult]:
    return [r for r in results if not r.passed and r.severity == "error"]


def render(results: list[CheckResult]) -> str:
    lines = []
    for r in results:
        mark = "✓" if r.passed else ("✗" if r.severity == "error" else "!")
        lines.append(f"  {mark} {r.stage:<14} {r.name:<38} {r.message}")
    return "\n".join(lines)
