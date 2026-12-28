"""B9: the seven business questions' SQL, checked against hand-calculated answers on tiny_export.

The expected numbers come from the table in lake_fixtures.tiny_export's docstring, worked out by
hand, not from the pipeline's own code.
"""

import re
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from pipeline.query.duckdb_engine import DuckDBEngine, split_statements
from pipeline.query.sample_results import QUESTIONS, collect, write_samples
from pipeline.tests.conftest import TinyLake

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"
R14_HEADER = "-- Revenue Rule (R14): Revenue includes only orders with"
D = Decimal


@pytest.fixture(scope="module")
def engine(tiny_lake: TinyLake) -> Iterator[DuckDBEngine]:
    engine = DuckDBEngine(tiny_lake.lake)
    yield engine
    engine.close()


def query(engine: DuckDBEngine, file: str, starts: str) -> list[dict[str, Any]]:
    """The statement in sql/<file> whose comment starts with `starts`."""
    matches = [sql for comment, sql in split_statements((SQL_DIR / file).read_text(encoding="utf-8")) if comment.startswith(starts)]
    assert len(matches) == 1, (file, starts, len(matches))
    return engine.query(matches[0])


def test_every_file_documents_r14_and_every_query_says_whether_it_applies_it() -> None:
    files = sorted(p.name for p in SQL_DIR.glob("*.sql"))
    assert files == ["cancelled_returned_analysis.sql", "customer_analysis.sql", "payment_analysis.sql", "product_analysis.sql",
                     "revenue_analysis.sql"]
    questions: set[int] = set()
    for name in files:
        text = (SQL_DIR / name).read_text(encoding="utf-8")
        assert text.startswith("-- ═══") and R14_HEADER in text and "See: pipeline/common/revenue.py" in text, name
        for comment, sql in split_statements(text):
            applies, skips = "Applies R14" in comment, "Does NOT apply R14" in comment
            assert applies != skips, (name, comment)
            questions.update(int(n) for n in re.findall(r"Question (\d)", comment))
            reads_lines = "enriched-orders" in sql
            if applies and reads_lines:  # straight from order lines: the filter must be in the query itself
                assert "order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')" in sql, (name, comment)
            if skips and reads_lines:
                assert "Does NOT apply R14 — intentionally includes all statuses" in comment, (name, comment)
    assert questions == {1, 2, 3, 4, 5, 6, 7}
    assert set(collect(SQL_DIR)) == set(QUESTIONS)  # a saved sample for each question


def test_q1_revenue_by_month_and_city(engine: DuckDBEngine) -> None:
    direct = query(engine, "revenue_analysis.sql", "Question 1: revenue by month, computed directly")
    # October: orders 1 (450) and 2 (100); order 3 is CANCELLED. November: 4 (300), 6 (350), 7 (100, 1 Nov in India); 5 RETURNED
    assert [(r["sale_month"], r["total_revenue"], r["total_orders"], r["total_items_sold"]) for r in direct] == [
        (10, D("550.00"), 2, 4), (11, D("750.00"), 3, 6)]
    cities = query(engine, "revenue_analysis.sql", "Question 1: revenue by city")
    assert [(r["city"], r["total_revenue"], r["orders"]) for r in cities] == [("Pune", D("850.00"), 3), ("Mumbai", D("450.00"), 2)]
    daily = query(engine, "revenue_analysis.sql", "Question 1: revenue by day")
    assert {str(r["sale_date"]): r["from_order_lines"] for r in daily} == {
        "2026-10-05": D("450.00"), "2026-10-10": D("100.00"), "2026-11-01": D("100.00"), "2026-11-02": D("300.00"), "2026-11-20": D("350.00")}
    assert all(r["difference"] == 0 for r in daily)


def test_q1_cross_check_order_lines_against_monthly_sales(engine: DuckDBEngine) -> None:
    """The SQL layer and the aggregation layer give the same months, to the paisa."""
    direct = query(engine, "revenue_analysis.sql", "Question 1: revenue by month, computed directly")
    aggregate = query(engine, "revenue_analysis.sql", "Question 1: revenue by month from the monthly-sales aggregate")
    keys = ("sale_year", "sale_month", "total_revenue", "total_orders", "total_items_sold")
    assert [tuple(r[k] for k in keys) for r in direct] == [tuple(r[k] for k in keys) for r in aggregate]
    assert sum(r["total_revenue"] for r in direct) == D("1300.00")


def test_q2_top_products_and_categories(engine: DuckDBEngine) -> None:
    by_revenue = query(engine, "product_analysis.sql", "Question 2: top 10 products by revenue")
    # Tea: 200 + 100 + 300 + 100 + 100 = 800 (8 units); Mug: 250 + 250 = 500 (2 units; 500 cancelled, 250 returned left out)
    assert [(r["product_name"], r["total_revenue"], r["total_quantity_sold"], r["order_count"]) for r in by_revenue] == [
        ("Tea", D("800.00"), 8, 5), ("Mug", D("500.00"), 2, 2)]
    by_units = query(engine, "product_analysis.sql", "Question 2: top 10 products by quantity sold")
    assert [r["product_name"] for r in by_units] == ["Tea", "Mug"]
    categories = query(engine, "product_analysis.sql", "Question 2: top categories")
    assert [(r["category"], r["total_revenue"], r["items_sold"], r["revenue_share_pct"], r["rank_by_units"]) for r in categories] == [
        ("Beverages", D("800.00"), 8, 61.54, 1), ("Kitchen", D("500.00"), 2, 38.46, 2)]
    unsold = query(engine, "product_analysis.sql", "Question 2: products with no sales")
    assert [r["product_name"] for r in unsold] == ["Lamp"]


def test_q3_most_frequent_customers(engine: DuckDBEngine) -> None:
    by_orders = query(engine, "customer_analysis.sql", "Question 3: most frequent customers")
    # Asha: orders 1, 4, 7 (her cancelled order 3 does not count) = 450 + 300 + 100; Ravi: 2 and 6 (5 was returned)
    assert [(r["customer_name"], r["order_count"], r["total_revenue"], r["avg_order_value"]) for r in by_orders] == [
        ("Asha Rao", 3, D("850.00"), D("283.33")), ("Ravi Iyer", 2, D("450.00"), D("225.00"))]
    by_spend = query(engine, "customer_analysis.sql", "Question 3: top 10 customers by total spend")
    assert [r["customer_id"] for r in by_spend] == [1, 2] and "email" not in by_spend[0]
    cities = query(engine, "customer_analysis.sql", "Question 3: customer count by city")
    assert {r["city"]: (r["customers"], r["customers_who_bought"]) for r in cities} == {"Delhi": (1, 0), "Mumbai": (1, 1), "Pune": (1, 1)}


def test_q4_payment_failure_percentage(engine: DuckDBEngine) -> None:
    [overall] = query(engine, "payment_analysis.sql", "Question 4: payment failure percentage overall")
    assert (overall["payments"], overall["failed"], overall["failure_rate_pct"], overall["success_rate_pct"]) == (8, 2, 25.0, 50.0)
    by_method = query(engine, "payment_analysis.sql", "Question 4: payment failure percentage by method")
    assert [(r["payment_method"], r["total_count"], r["failed_count"], r["failure_rate_pct"]) for r in by_method] == [
        ("COD", 1, 1, D("100.00")), ("CARD", 2, 1, D("50.00")), ("UPI", 4, 0, D("0.00")), ("WALLET", 1, 0, D("0.00"))]


def test_q5_cancelled_and_returned_orders(engine: DuckDBEngine) -> None:
    statuses = query(engine, "cancelled_returned_analysis.sql", "Question 5: count and percentage")
    assert {r["order_status"]: (r["orders"], r["orders_pct"], r["line_total"], r["counts_as_revenue"]) for r in statuses} == {
        "DELIVERED": (3, 42.86, D("900.00"), True), "SHIPPED": (1, 14.29, D("100.00"), True),
        "PLACED": (1, 14.29, D("300.00"), True), "CANCELLED": (1, 14.29, D("500.00"), False),
        "RETURNED": (1, 14.29, D("250.00"), False)}
    lost = query(engine, "cancelled_returned_analysis.sql", "Question 5: lost revenue by status")
    assert [(r["order_status"], r["orders"], r["lost_revenue"], r["pct_of_all_order_value"]) for r in lost] == [
        ("CANCELLED", 1, D("500.00"), 24.39), ("RETURNED", 1, D("250.00"), 12.2)]
    months = query(engine, "cancelled_returned_analysis.sql", "Question 5: cancellation and return rate by month")
    assert [(r["month"], r["orders"], r["cancelled"], r["returned"], r["cancel_rate_pct"], r["return_rate_pct"]) for r in months] == [
        (10, 3, 1, 0, 33.33, 0.0), (11, 4, 0, 1, 0.0, 25.0)]
    [product] = query(engine, "cancelled_returned_analysis.sql", "Question 5: top 10 products by cancellation")
    assert (product["product_name"], product["cancelled_orders"], product["cancelled_units"], product["cancelled_value"]) == (
        "Mug", 1, 2, D("500.00"))
    cities = query(engine, "cancelled_returned_analysis.sql", "Question 5: top 10 cities by return rate")
    assert [(r["city"], r["orders"], r["returned"], r["return_rate_pct"]) for r in cities] == [("Mumbai", 3, 1, 33.33), ("Pune", 4, 0, 0.0)]


def test_q5_revenue_plus_lost_revenue_is_every_order_line(engine: DuckDBEngine) -> None:
    lost = sum(r["lost_revenue"] for r in query(engine, "cancelled_returned_analysis.sql", "Question 5: lost revenue by status"))
    revenue = sum(r["total_revenue"] for r in query(engine, "revenue_analysis.sql", "Question 1: revenue by month, computed directly"))
    [everything] = engine.query("SELECT sum(line_total) AS total FROM enriched_orders")
    assert (revenue, lost, everything["total"]) == (D("1300.00"), D("750.00"), D("2050.00"))
    assert revenue + lost == everything["total"]


def test_q6_low_inventory(engine: DuckDBEngine) -> None:
    low = query(engine, "product_analysis.sql", "Question 6: low inventory")
    # Tea has 0, Mug 10 (the threshold itself is low), Lamp 11 is not
    assert [(r["product_name"], r["category"], r["stock_quantity"], r["stock_level"]) for r in low] == [
        ("Tea", "Beverages", 0, "OUT_OF_STOCK"), ("Mug", "Kitchen", 10, "LOW")]


def test_q7_month_over_month_growth_from_daily_sales(engine: DuckDBEngine) -> None:
    months = query(engine, "revenue_analysis.sql", "Question 7: month-over-month growth")
    # (750 - 550) / 550 = 36.36 %; no month before October
    assert [(r["sale_month"], r["total_revenue"], r["previous_month_revenue"], r["growth_pct_from_daily"]) for r in months] == [
        (10, D("550.00"), None, None), (11, D("750.00"), D("550.00"), 36.36)]
    assert [r["growth_pct_from_monthly_sales"] for r in months] == [None, 36.36]


def test_sample_results_are_written_without_emails(engine: DuckDBEngine, tmp_path: Path) -> None:
    written = write_samples(engine.lake_dir, tmp_path)
    assert sorted(p.stem for p in written) == sorted(QUESTIONS)
    for path in written:
        text = path.read_text(encoding="utf-8")
        assert text.startswith(f"# {QUESTIONS[path.stem]}") and "Generated " in text and "| --- |" in text
        assert re.findall(r"[\w.+-]+@[\w-]+\.\w+", text) == []  # no address but the mask
    assert "| Tea | Beverages | RH-0001-01 | WH-001 | 0 | OUT_OF_STOCK |" in (tmp_path / "low_inventory.md").read_text()
