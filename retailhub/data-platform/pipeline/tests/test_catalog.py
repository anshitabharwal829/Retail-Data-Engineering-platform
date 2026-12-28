"""The catalog: it loads, it is consistent, it matches the export, and it refuses bad entries."""

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from pipeline.catalog import CatalogError, get_location, get_schema, list_datasets, load_catalog
from pipeline.catalog.catalog import DEFAULT_FILE, parse
from scripts.export_data import COLUMNS  # the export's CSV columns


def raw_catalog() -> dict[str, Any]:
    return yaml.safe_load(DEFAULT_FILE.read_text(encoding="utf-8"))


def test_get_schema_describes_columns_and_keys() -> None:
    schema = get_schema("customers")
    assert schema["file"] == "customers.csv" and schema["format"] == "csv"
    assert schema["columns"][0] == {"name": "customer_id", "type": "integer", "nullable": False, "primary_key": True}
    assert schema["business_key"] == ["customer_id"]
    orders = get_schema("orders")
    assert {"column": "customer_id", "references": "customers.customer_id"} in orders["foreign_keys"]
    status = next(c for c in orders["columns"] if c["name"] == "order_status")
    assert status["allowed"] == ["PLACED", "SHIPPED", "DELIVERED", "CANCELLED", "RETURNED"]


def test_get_location_per_layer(tmp_path: Path) -> None:
    assert get_location("customers", "raw", tmp_path) == tmp_path / "lake/raw/customers"
    assert get_location("orders", "processed", tmp_path) == tmp_path / "lake/processed/orders"
    assert get_location("events", "rejected", tmp_path) == tmp_path / "lake/rejected/events"
    assert get_location("daily_sales", "analytics", tmp_path) == tmp_path / "lake/analytics/daily-sales"
    assert get_location("fact_sales", "analytics", tmp_path) == tmp_path / "lake/analytics/star-schema/fact_sales"
    with pytest.raises(CatalogError, match="no processed location"):
        get_location("products_api", "processed", tmp_path)
    with pytest.raises(CatalogError, match="only has an analytics location"):
        get_location("daily_sales", "raw", tmp_path)
    with pytest.raises(CatalogError, match="unknown dataset"):
        get_location("nope", "raw", tmp_path)
    with pytest.raises(CatalogError, match="unknown layer"):
        get_location("customers", "gold", tmp_path)


def test_catalog_matches_the_export_columns() -> None:
    """The CSV exports and the catalog must agree, column for column, in order."""
    catalog = load_catalog()
    for name, columns in COLUMNS.items():
        assert [c.name for c in catalog.dataset(name).columns if not c.optional] == columns, name


def test_events_has_optional_received_at() -> None:
    column = load_catalog().dataset("events").column("received_at")
    assert column is not None and column.optional and column.type == "timestamp"


def test_legacy_inventory_uses_inventory_schema() -> None:
    catalog = load_catalog()
    assert catalog.dataset("inventory_legacy").column_names == catalog.dataset("inventory").column_names
    assert catalog.dataset("inventory_legacy").optional_dataset


def test_list_datasets() -> None:
    assert list_datasets(include_optional=False) == ["customers", "products", "orders", "payments", "inventory", "events"]
    assert {"inventory_legacy", "products_api"} <= set(list_datasets())
    assert len(load_catalog().analytics) == 14


@pytest.mark.parametrize(("change", "message"), [
    (lambda c: c["datasets"]["customers"]["columns"][0].update(type="int"), "unknown type"),
    (lambda c: c["datasets"]["customers"].update(business_key=["nope"]), "business key nope"),
    (lambda c: c["datasets"]["orders"]["foreign_keys"].append({"column": "sku", "references": "products.nope"}), "not in the catalog"),
    (lambda c: c["datasets"]["orders"]["locations"].update(raw="lake/processed/orders/"), "not inside lake/raw"),
    (lambda c: c["datasets"]["customers"]["columns"].append({"name": "email", "type": "string"}), "listed twice"),
    (lambda c: c["datasets"]["customers"].update(format="parquet"), "format must be"),
    (lambda c: c["analytics"]["daily_sales"].update(built_from=["sales"]), "unknown datasets"),
    (lambda c: c["layers"].pop("rejected"), "layers must be"),
])
def test_bad_catalogs_are_refused(change: Any, message: str) -> None:
    data = copy.deepcopy(raw_catalog())
    change(data)
    with pytest.raises(CatalogError, match=message):
        parse(data)


def test_catalog_file_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = raw_catalog()
    data["datasets"]["customers"]["columns"].append({"name": "loyalty_tier", "type": "string", "nullable": True})
    other = tmp_path / "schemas.yaml"
    other.write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setenv("CATALOG_FILE", str(other))
    assert get_schema("customers")["columns"][-1]["name"] == "loyalty_tier"
    monkeypatch.delenv("CATALOG_FILE")
    assert get_schema("customers")["columns"][-1]["name"] == "updated_at"
