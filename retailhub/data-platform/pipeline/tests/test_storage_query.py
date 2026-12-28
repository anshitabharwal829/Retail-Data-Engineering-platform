"""B8: Parquet everywhere, the partition layout, DuckDB over the lake, the .sql files and the benchmark."""

import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from pipeline.__main__ import main as pipeline_main
from pipeline.benchmarks.format_comparison import main as benchmark_main
from pipeline.benchmarks.format_comparison import update_doc
from pipeline.catalog import CatalogError, load_catalog
from pipeline.catalog.catalog import parse
from pipeline.common import storage
from pipeline.common.gold import read_gold
from pipeline.common.logging_utils import JobLogger
from pipeline.common.revenue import apply_revenue_filter
from pipeline.ingestion.file_ingestion import ingest
from pipeline.query.__main__ import main as query_main
from pipeline.query.duckdb_engine import DuckDBEngine, split_statements
from pipeline.tests.lake_fixtures import make_export

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"
MAY_BE_EMPTY = "may be empty"


@pytest.fixture(scope="module")
def lake(spark: SparkSession, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """clean → join → aggregate once, on orders spread over September to November (one every 10 hours)."""
    root = tmp_path_factory.mktemp("b8")
    lake = root / "data" / "lake"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATA_DIR", str(root / "data"))
        export = make_export(root / "exports", orders=200, order_spacing_minutes=600)
        log = JobLogger("test", log_dir=root / "logs")
        ingest(export, lake / "raw", ["customers", "products", "orders", "payments", "inventory", "events"], log)
        log.close()
        assert pipeline_main(["--all", "--raw-dir", str(lake / "raw"), "--lake-dir", str(lake)]) == 0
    yield lake


@pytest.fixture(scope="module")
def engine(lake: Path) -> Iterator[DuckDBEngine]:
    engine = DuckDBEngine(lake)
    yield engine
    engine.close()


def every_dataset() -> list[tuple[str, str, tuple[str, ...]]]:
    catalog = load_catalog()
    out = [(name, "processed", e.partition_by) for name, e in catalog.datasets.items() if "processed" in e.locations]
    return out + [(name, "analytics", a.partition_by) for name, a in catalog.analytics.items()]


def folder_of(lake: Path, name: str, layer: str) -> Path:
    catalog = load_catalog()
    location = catalog.datasets[name].locations["processed"] if layer == "processed" else catalog.analytics[name].location
    return lake / Path(location).relative_to("lake")


def test_every_processed_and_analytics_output_is_parquet(lake: Path) -> None:
    checked = 0
    for name, layer, _ in every_dataset():
        build = storage.current_build(folder_of(lake, name, layer))
        assert build is not None, f"{layer}/{name} has no build"
        manifest = storage.read_manifest(build)
        assert (manifest["format"], manifest["compression"]) == ("parquet", "snappy"), name
        files = storage.parquet_files(build)
        assert files and all(f.name.endswith(".snappy.parquet") for f in files), name
        for f in files:  # a Parquet file starts and ends with the magic bytes PAR1
            data = f.read_bytes()
            assert data[:4] == data[-4:] == b"PAR1", f
        everything = [p for p in build.rglob("*") if p.is_file()]
        assert {p.suffix for p in everything} <= {".parquet", ".json"}, name  # no CSV, JSON lines or .crc files
        assert storage.count_parquet(build) == manifest["rows"], name
        checked += 1
    assert checked == len(every_dataset()) == 20


def test_partitioned_datasets_have_date_folders(lake: Path) -> None:
    partitioned = {name: by for name, _, by in every_dataset() if by}
    assert partitioned == {"events": ("event_year", "event_month"), "enriched_orders": ("order_year", "order_month"),
                           "fact_sales": ("order_year", "order_month"), "daily_sales": ("year", "month"),
                           "monthly_sales": ("sale_year",), "payment_analysis": ("year", "month")}
    for name, layer, by in every_dataset():
        folder = folder_of(lake, name, layer)
        if not folder.exists():
            continue
        if by:
            assert (folder / "_manifest.json").is_file() and not list(folder.glob("batch_id=*")), name
            for f in storage.parquet_files(folder):
                levels = f.relative_to(folder).parts[:-1]
                assert [level.split("=")[0] for level in levels] == list(by), (name, levels)
                assert all(level.split("=")[1].isdigit() for level in levels), (name, levels)
        else:
            builds = [p.name for p in folder.iterdir()]
            assert len(builds) == 1 and builds[0].startswith("batch_id="), (name, builds)
    months = sorted(p.name for p in (lake / "analytics/enriched-orders/order_year=2026").iterdir())
    assert months == ["order_month=10", "order_month=11", "order_month=9"]


def test_partition_columns_and_batch_id_are_in_the_rows(spark: SparkSession, lake: Path) -> None:
    enriched = read_gold(spark, lake / "analytics", "enriched_orders")
    assert {"order_year", "order_month", "batch_id"} <= set(enriched.df.columns)
    assert enriched.df.select("batch_id").distinct().collect()[0][0] == enriched.batch_id
    # the folders hold IST months: an order at 20:00 UTC on 30 September is an October order
    mismatched = enriched.df.where(F.month(F.from_utc_timestamp("order_timestamp", "Asia/Kolkata")) != F.col("order_month")).count()
    assert mismatched == 0


def test_duckdb_reads_every_output(lake: Path, engine: DuckDBEngine) -> None:
    names = {t.name for t in engine.tables}
    assert names == {name for name, _, _ in every_dataset()}
    for table in engine.tables:
        build = storage.current_build(table.folder)
        assert build is not None
        [row] = engine.query(f'SELECT count(*) AS n FROM "{table.name}"')
        assert row["n"] == storage.read_manifest(build)["rows"], table.name
    [day] = engine.query("SELECT * FROM daily_sales ORDER BY sale_date LIMIT 1")
    assert {"sale_date", "total_revenue", "year", "month"} <= set(day) and isinstance(day["total_revenue"], Decimal)
    assert engine.query_df("SELECT count(*) AS n FROM customers")["n"][0] == 40


def test_partition_pruning_reads_fewer_files(lake: Path, engine: DuckDBEngine) -> None:
    source = "read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')"
    everything = engine.profile(f"SELECT order_id FROM {source}")
    october = engine.profile(f"SELECT order_id FROM {source} WHERE order_year = 2026 AND order_month = 10")
    by_timestamp = engine.profile(f"SELECT order_id FROM {source} WHERE date_trunc('month', order_timestamp) = TIMESTAMPTZ '2026-10-01 00:00+05:30'")
    assert everything.files_read == everything.files_total == 3
    assert october.files_read == 1 < everything.files_read and october.files_total == 3
    assert by_timestamp.files_read == 3  # a filter that is not on the partition columns cannot prune
    assert october.rows == by_timestamp.rows > 0 and october.rows < everything.rows


@pytest.mark.parametrize("sql_file", sorted(SQL_DIR.glob("*.sql")), ids=lambda p: p.name)
def test_sql_files_run_and_return_rows(sql_file: Path, engine: DuckDBEngine) -> None:
    statements = split_statements(sql_file.read_text(encoding="utf-8"))
    assert len(statements) >= 4, [t for t, _ in statements]
    for title, sql in statements:
        assert "read_parquet('data/lake/" in sql, title
        rows = engine.query(sql)
        assert rows or MAY_BE_EMPTY in title, title
    assert query_main(["--lake-dir", str(engine.lake_dir), "--file", str(sql_file)]) == 0


def test_the_sql_files_apply_the_revenue_rule() -> None:
    for sql_file in SQL_DIR.glob("*.sql"):
        for title, sql in split_statements(sql_file.read_text(encoding="utf-8")):
            if "enriched-orders" in sql and "Does NOT apply R14" not in title:  # B9: the cancelled/returned queries say so
                assert "order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')" in sql, (sql_file.name, title)


def test_products_with_no_sales(engine: DuckDBEngine) -> None:
    title, sql = next(s for s in split_statements((SQL_DIR / "product_analysis.sql").read_text()) if "no sales" in s[0])
    unsold = {r["product_id"] for r in engine.query(sql)}
    sold = {r["product_id"] for r in engine.query("SELECT product_id FROM product_performance")}
    assert unsold == set(range(1, 31)) - sold and not unsold & sold


def test_revenue_in_duckdb_matches_the_aggregation(spark: SparkSession, lake: Path, engine: DuckDBEngine) -> None:
    [daily] = engine.query("SELECT sum(total_revenue) AS r FROM read_parquet('data/lake/analytics/daily-sales/**/*.parquet')")
    [lines] = engine.query("SELECT sum(line_total) AS r FROM enriched_orders WHERE order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')")
    spark_revenue = apply_revenue_filter(read_gold(spark, lake / "analytics", "enriched_orders").df).agg(F.sum("line_total")).first()
    manifest = storage.read_manifest(lake / "analytics/daily-sales")
    checked = next(c for c in manifest["checks"] if c.startswith("revenue (R14)"))
    assert spark_revenue is not None and daily["r"] == lines["r"] == spark_revenue[0] > 0
    assert checked == f"revenue (R14) from enriched_orders: ₹{daily['r']:,.2f}"
    [monthly] = engine.query("SELECT sum(total_revenue) AS r FROM monthly_sales")
    assert monthly["r"] == daily["r"]


def test_the_query_cli(lake: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    assert query_main(["--lake-dir", str(lake), "--sql", "SELECT count(*) AS days FROM daily_sales; SELECT 1 AS one"]) == 0
    out = capsys.readouterr().out
    assert "days" in out and "one" in out
    assert query_main(["--lake-dir", str(lake), "--sql", "SELECT * FROM no_such_table"]) == 1
    assert "ERROR" in capsys.readouterr().out

    lines = iter([".tables", "SELECT sale_date", "FROM daily_sales ORDER BY sale_date LIMIT 2;", "exit"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(lines))
    assert query_main(["--lake-dir", str(lake)]) == 0
    out = capsys.readouterr().out
    assert "fact_sales" in out and "partitioned by order_year, order_month" in out and "2026-09" in out


def test_split_statements_keeps_quotes_and_titles() -> None:
    text = "-- file header\n\n-- First: one\nSELECT 'a;b' AS x; -- trailing\n-- Second\n-- query\nSELECT 2;\n-- only a comment\n"
    assert split_statements(text) == [("First: one", "SELECT 'a;b' AS x"), ("Second\nquery", "SELECT 2")]


def test_catalog_partition_settings_are_checked() -> None:
    data = json.loads(json.dumps(load_catalog_dict()))
    data["analytics"]["daily_sales"]["partition_by"] = ["sale_day"]
    with pytest.raises(CatalogError, match="year or …month"):
        parse(data)
    data = json.loads(json.dumps(load_catalog_dict()))
    data["datasets"]["events"]["partition_source"] = "no_such_column"
    with pytest.raises(CatalogError, match="partition_source"):
        parse(data)


def load_catalog_dict() -> dict[str, object]:
    import yaml

    path = Path(__file__).resolve().parents[1] / "catalog" / "schemas.yaml"
    loaded: dict[str, object] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


def test_benchmark_writes_the_tables(lake: Path, tmp_path: Path) -> None:
    doc = tmp_path / "performance.md"
    doc.write_text("# x\n<!-- format-comparison:start -->\nold\n<!-- format-comparison:end -->\n"
                   "<!-- partition-pruning:start -->\n<!-- partition-pruning:end -->\nend\n", encoding="utf-8")
    assert benchmark_main(["--lake-dir", str(lake), "--output-dir", str(tmp_path / "bench"), "--runs", "1", "--update-doc", str(doc)]) == 0
    report = json.loads((tmp_path / "bench/format_comparison.json").read_text())
    sizes = {r["name"]: r["size_bytes"] for r in report["formats"]}
    assert {"CSV", "JSON (lines)", "Parquet + Snappy", "Parquet + Gzip", "ORC + Snappy"} <= set(sizes)
    assert sizes["Parquet + Snappy"] < sizes["CSV"] < sizes["JSON (lines)"]
    assert all(r["rows"] == report["meta"]["rows"] for r in report["formats"])
    pruned = {p["query"]: (p["files_read"], p["files_total"]) for p in report["pruning"]}
    assert pruned["partitioned, filter on the partition columns"] == (1, 3)
    assert pruned["partitioned, filter on order_timestamp"] == (3, 3)
    text = doc.read_text()
    assert "old" not in text and "| Parquet + Snappy |" in text and "1 of 3" in text and text.endswith("end\n")
    with pytest.raises(SystemExit, match="markers"):
        update_doc(tmp_path / "bench/format_comparison.md", {"format-comparison": "x"})
