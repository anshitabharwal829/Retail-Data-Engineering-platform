"""Check the newest raw batch of every dataset against the catalog (phase B4).

    docker compose run --rm pipeline python -m pipeline.catalog.validate                       # $DATA_DIR/lake/raw
    docker compose run --rm pipeline python -m pipeline.catalog.validate --data-dir /data/test-lake/raw --verbose

For each dataset in the catalog it reads the newest ingest_date=…/batch_id=… folder and reports:

    ✓  the file matches its catalog entry
    ⚠  it can be read, but has something the catalog does not expect: an unexpected column,
       broken lines, encoding damage, empty values in a NOT NULL column, values outside the
       allowed list. Raw data may hold these; cleaning (B5) deals with them.
    ✗  it does not fit: a required column is missing, values are of the wrong type, the file is
       not valid for its format, its row count disagrees with its manifest, or a core dataset has
       no batch at all. Jobs that rely on the catalog would break on it.
    –  an optional dataset that has not been landed

Exit code 1 if anything is ✗.
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from pipeline.catalog import Catalog, DatasetEntry, load_catalog
from pipeline.catalog.catalog import DEFAULT_FILE
from pipeline.common.config import load_settings
from pipeline.common.lake import latest_batch
from pipeline.common.profiling import Profile, profile_file

MARK = {"ok": "✓", "warn": "⚠", "error": "✗", "absent": "–"}


@dataclass
class Check:
    dataset: str
    file: str
    status: str = "ok"
    batch: Path | None = None
    rows: int = 0
    columns: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    profile: Profile | None = None

    def settle(self) -> "Check":
        if self.status != "absent":
            self.status = "error" if self.errors else "warn" if self.warnings else "ok"
        return self


def raw_folder(catalog: Catalog, entry: DatasetEntry, raw_root: Path) -> Path:
    """The dataset's folder under raw_root, from its catalog location (lake/raw/customers/ -> customers)."""
    return raw_root / Path(entry.locations["raw"]).relative_to(catalog.layers["raw"])


def check_dataset(catalog: Catalog, entry: DatasetEntry, raw_root: Path) -> Check:
    check = Check(entry.name, entry.file)
    batch = latest_batch(raw_folder(catalog, entry, raw_root))
    if batch is None or not (batch / entry.file).is_file():
        if entry.optional_dataset:
            check.status = "absent"
            check.notes.append("not landed (optional)")
        else:
            check.errors.append("no batch landed")
        return check.settle()
    check.batch = batch
    profile = check.profile = profile_file(batch / entry.file, entry)
    check.rows, check.columns = profile.rows, len(profile.columns)

    # Schema: the shape of the file
    check.errors += [f"missing column: {name}" for name in profile.missing_columns]
    check.errors += profile.errors
    for name, column in profile.column_profiles.items():
        if column.expected and column.mismatches:
            check.errors.append(f"type mismatch: {name} expected {column.expected}, "
                                f"{column.mismatches:,} values look like {column.inferred}")
    check.warnings += [f"extra column: {name} (not in catalog)" for name in profile.extra_columns]
    check.warnings += [w for w in profile.warnings
                       if not w.startswith(("missing ", "unexpected ")) and " values are not " not in w]
    # Content the catalog defines: NOT NULL and allowed values
    for name, column in profile.column_profiles.items():
        if column.null_violations:
            check.warnings.append(f"{name}: {column.null_violations:,} empty values in a NOT NULL column")
        if column.not_allowed:
            check.warnings.append(f"{name}: {column.not_allowed:,} values outside the allowed list "
                                  f"(e.g. {', '.join(repr(v) for v in column.not_allowed_examples)})")
    if profile.optional_present:
        check.notes.append(f"includes optional {', '.join(profile.optional_present)}")

    manifest = batch / "_manifest.json"
    if manifest.is_file():
        expected_rows = json.loads(manifest.read_text(encoding="utf-8")).get("rows")
        if expected_rows is not None and expected_rows != profile.rows:
            check.errors.append(f"the file has {profile.rows:,} rows but its manifest says {expected_rows:,}")
    return check.settle()


def validate(raw_root: Path, catalog: Catalog | None = None, names: list[str] | None = None) -> list[Check]:
    catalog = catalog or load_catalog()
    return [check_dataset(catalog, catalog.dataset(name), raw_root) for name in (names or list(catalog.datasets))]


def render(checks: list[Check], raw_root: Path, catalog_file: str, verbose: bool = False) -> str:
    width = max(len(f"{c.dataset}/{c.file}") for c in checks) + 1
    lines = ["Schema Validation Report", "========================", f"catalog: {catalog_file}", f"data:    {raw_root}", ""]
    for c in checks:
        label = c.file if c.file.split(".")[0] == c.dataset else f"{c.dataset}/{c.file}"
        if c.status == "ok":
            headline = f"schema matches ({c.columns} columns, {c.rows:,} rows)"
        elif c.status == "absent":
            headline = c.notes[0]
        else:
            headline = (c.errors or c.warnings)[0]
        extra = [n for n in c.notes if c.status != "absent"]
        lines.append(f"{label:<{width}}: {MARK[c.status]} {headline}" + (f"; {'; '.join(extra)}" if extra else ""))
        if c.status in ("warn", "error"):
            for message in (c.errors + c.warnings)[1:]:
                lines.append(f"{'':<{width}}  {'✗' if message in c.errors else '⚠'} {message}")
        if verbose and c.batch is not None:
            lines.append(f"{'':<{width}}  batch: {c.batch.relative_to(raw_root) if c.batch.is_relative_to(raw_root) else c.batch}")
            if c.profile:
                for name, p in c.profile.column_profiles.items():
                    pad = " " * (width + 4)
                    lines.append(f"{pad}{name:<22} expected {p.expected or '-':<10} inferred {p.inferred:<10} nulls {p.nulls:,}")
    counts = {s: sum(c.status == s for c in checks) for s in MARK}
    lines += ["", f"{counts['ok']} match, {counts['warn']} with warnings, {counts['error']} failing, {counts['absent']} not landed"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, default=settings.raw_dir, help="the raw layer to check (default: the lake's raw/)")
    parser.add_argument("--catalog", type=Path, default=None, help="catalog file (default: CATALOG_FILE or pipeline/catalog/schemas.yaml)")
    parser.add_argument("--dataset", action="append", help="check only this dataset (can repeat)")
    parser.add_argument("--verbose", action="store_true", help="show each dataset's batch and column types")
    args = parser.parse_args(argv)

    catalog = load_catalog(args.catalog)
    checks = validate(args.data_dir, catalog, args.dataset)
    shown = args.catalog or os.environ.get("CATALOG_FILE") or DEFAULT_FILE
    print(render(checks, args.data_dir, str(shown), args.verbose))
    return 1 if any(c.status == "error" for c in checks) else 0


if __name__ == "__main__":
    sys.exit(main())
