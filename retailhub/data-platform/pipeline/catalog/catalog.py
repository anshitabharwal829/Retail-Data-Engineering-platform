"""The schema catalog: metadata about the lake's datasets, loaded from schemas.yaml.

    from pipeline.catalog import get_schema, get_location

    get_schema("customers")["columns"][0]
    # {"name": "customer_id", "type": "integer", "nullable": False, "primary_key": True}
    get_location("customers", layer="raw")        # Path("data/lake/raw/customers")
    get_location("daily_sales", layer="analytics")

The catalog describes data; it holds none. Asking it what a dataset looks like, or where it lives,
never opens a data file. It is checked when it loads: every type is known, keys and foreign keys
name real columns, and every location sits inside its layer.

CATALOG_FILE overrides the file (tests do this; see the schema evolution test).
"""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

DEFAULT_FILE = Path(__file__).with_name("schemas.yaml")
TYPES = {"integer", "decimal", "string", "timestamp", "boolean", "object"}
LAYERS = ("raw", "processed", "analytics", "rejected")


class CatalogError(ValueError):
    pass


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    nullable: bool
    primary_key: bool = False
    optional: bool = False  # only some files carry it
    allowed: tuple[str, ...] | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"name": self.name, "type": self.type, "nullable": self.nullable}
        if self.primary_key:
            out["primary_key"] = True
        if self.optional:
            out["optional"] = True
        if self.allowed is not None:
            out["allowed"] = list(self.allowed)
        return out


@dataclass(frozen=True)
class DatasetEntry:
    name: str
    description: str
    file: str
    format: str  # csv, json (array of objects) or jsonl
    business_key: tuple[str, ...]
    columns: tuple[Column, ...]
    foreign_keys: tuple[dict[str, str], ...]
    locations: dict[str, str]
    optional_dataset: bool = False  # e.g. only data/dirty has it
    source: str = "export"  # export (a file from scripts.export_data) or api
    partition_by: tuple[str, ...] = ()  # the processed Parquet's partition columns (B8); empty: one batch_id folder
    partition_source: str | None = None  # the timestamp or date the partition columns are derived from

    @property
    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]

    def column(self, name: str) -> Column | None:
        return next((c for c in self.columns if c.name == name), None)


@dataclass(frozen=True)
class AnalyticsEntry:
    name: str
    description: str
    built_from: tuple[str, ...]
    phase: str
    location: str
    partition_by: tuple[str, ...] = ()
    partition_source: str | None = None


@dataclass(frozen=True)
class Catalog:
    version: int
    layers: dict[str, str]
    datasets: dict[str, DatasetEntry]
    analytics: dict[str, AnalyticsEntry]

    def dataset(self, name: str) -> DatasetEntry:
        try:
            return self.datasets[name]
        except KeyError:
            raise CatalogError(f"unknown dataset {name!r}; the catalog has {', '.join(self.datasets)}") from None

    def schema(self, name: str) -> dict[str, Any]:
        entry = self.dataset(name)
        return {
            "dataset": entry.name,
            "description": entry.description,
            "file": entry.file,
            "format": entry.format,
            "business_key": list(entry.business_key),
            "columns": [c.as_dict() for c in entry.columns],
            "foreign_keys": [dict(fk) for fk in entry.foreign_keys],
        }

    def location(self, name: str, layer: str = "raw", data_dir: Path | None = None) -> Path:
        if layer not in LAYERS:
            raise CatalogError(f"unknown layer {layer!r}; layers are {', '.join(LAYERS)}")
        if name in self.analytics:
            if layer != "analytics":
                raise CatalogError(f"{name} is an analytics dataset: it only has an analytics location")
            relative = self.analytics[name].location
        else:
            entry = self.dataset(name)
            if layer not in entry.locations:
                raise CatalogError(f"{name} has no {layer} location (it has {', '.join(entry.locations)})")
            relative = entry.locations[layer]
        base = data_dir if data_dir is not None else Path(os.environ.get("DATA_DIR", "data"))
        return base / relative

    def core_datasets(self) -> list[str]:
        return [name for name, entry in self.datasets.items() if not entry.optional_dataset]


def _columns(name: str, raw: list[dict[str, Any]]) -> tuple[Column, ...]:
    columns = []
    for item in raw:
        if item.get("type") not in TYPES:
            raise CatalogError(f"{name}.{item.get('name')}: unknown type {item.get('type')!r}")
        allowed = item.get("allowed")
        columns.append(Column(
            name=item["name"], type=item["type"], nullable=bool(item.get("nullable", True)),
            primary_key=bool(item.get("primary_key", False)), optional=bool(item.get("optional", False)),
            allowed=tuple(str(v) for v in allowed) if allowed is not None else None,
        ))
    names = [c.name for c in columns]
    if len(names) != len(set(names)):
        raise CatalogError(f"{name}: a column is listed twice")
    return tuple(columns)


def parse(data: dict[str, Any]) -> Catalog:
    layers = data.get("layers", {})
    if set(layers) != set(LAYERS):
        raise CatalogError(f"layers must be exactly {', '.join(LAYERS)}")
    raw_sets = data.get("datasets", {})
    datasets: dict[str, DatasetEntry] = {}
    for name, item in raw_sets.items():
        if "same_schema_as" in item:  # a variant file, checked against another dataset's schema
            base = raw_sets.get(item["same_schema_as"])
            if base is None:
                raise CatalogError(f"{name}: same_schema_as names an unknown dataset")
            columns_raw, fks = base["columns"], base.get("foreign_keys", [])
        else:
            columns_raw, fks = item.get("columns", []), item.get("foreign_keys", [])
        if item.get("source", "export") not in ("export", "api"):
            raise CatalogError(f"{name}: source must be export or api")
        if item.get("format") not in ("csv", "json", "jsonl"):
            raise CatalogError(f"{name}: format must be csv, json or jsonl")
        datasets[name] = DatasetEntry(
            name=name, description=item.get("description", ""), file=item["file"], format=item["format"],
            business_key=tuple(item.get("business_key", [])), columns=_columns(name, columns_raw),
            foreign_keys=tuple(dict(fk) for fk in fks), locations=dict(item.get("locations", {})),
            optional_dataset=bool(item.get("optional_dataset", False)), source=item.get("source", "export"),
            partition_by=tuple(item.get("partition_by", [])), partition_source=item.get("partition_source"),
        )
    analytics = {
        name: AnalyticsEntry(name, item.get("description", ""), tuple(item.get("built_from", [])), item.get("phase", ""), item["location"],
                             tuple(item.get("partition_by", [])), item.get("partition_source"))
        for name, item in data.get("analytics", {}).items()
    }
    catalog = Catalog(int(data.get("version", 1)), dict(layers), datasets, analytics)
    _check(catalog)
    return catalog


def _check(catalog: Catalog) -> None:
    for entry in catalog.datasets.values():
        names = set(entry.column_names)
        for key in entry.business_key:
            if key not in names:
                raise CatalogError(f"{entry.name}: business key {key} is not a column")
        for fk in entry.foreign_keys:
            if fk["column"] not in names:
                raise CatalogError(f"{entry.name}: foreign key column {fk['column']} is not a column")
            table, _, column = fk["references"].partition(".")
            target = catalog.datasets.get(table)
            if target is None or column not in target.column_names:
                raise CatalogError(f"{entry.name}.{fk['column']} references {fk['references']}, which is not in the catalog")
        if entry.partition_source and entry.partition_source not in names:
            raise CatalogError(f"{entry.name}: partition_source {entry.partition_source} is not a column")
        for layer, location in entry.locations.items():
            if layer not in LAYERS or not location.startswith(catalog.layers[layer] + "/"):
                raise CatalogError(f"{entry.name}: the {layer} location {location} is not inside {catalog.layers.get(layer)}")
    partitioned: list[DatasetEntry | AnalyticsEntry] = [*catalog.datasets.values(), *catalog.analytics.values()]
    for part in partitioned:
        if bad := [c for c in part.partition_by if not c.endswith(("year", "month"))]:
            raise CatalogError(f"{part.name}: partition columns must be …year or …month: {', '.join(bad)}")
    for item in catalog.analytics.values():
        if not item.location.startswith(catalog.layers["analytics"] + "/"):
            raise CatalogError(f"{item.name}: location {item.location} is not inside the analytics layer")
        unknown = [s for s in item.built_from if s not in catalog.datasets and s not in catalog.analytics]
        if unknown:
            raise CatalogError(f"{item.name} is built from unknown datasets: {', '.join(unknown)}")


@lru_cache(maxsize=8)
def _load(path: Path, mtime: float) -> Catalog:
    with path.open(encoding="utf-8") as handle:
        return parse(yaml.safe_load(handle))


def load_catalog(path: Path | None = None) -> Catalog:
    """The catalog in `path`, CATALOG_FILE or schemas.yaml. Re-read when the file changes."""
    chosen = path or Path(os.environ.get("CATALOG_FILE", DEFAULT_FILE))
    return _load(chosen, chosen.stat().st_mtime)


def get_schema(name: str) -> dict[str, Any]:
    return load_catalog().schema(name)


def get_location(name: str, layer: str = "raw", data_dir: Path | None = None) -> Path:
    return load_catalog().location(name, layer, data_dir)


def list_datasets(include_optional: bool = True) -> list[str]:
    catalog = load_catalog()
    return list(catalog.datasets) if include_optional else catalog.core_datasets()
