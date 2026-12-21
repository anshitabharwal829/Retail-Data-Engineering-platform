"""Read CSV/JSON/JSONL files and report row counts and inferred schema."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from ingestion.common import get_logger

log = get_logger("file_ingestion")


def read_records(path: Path) -> list[dict[str, Any]]:
    """Load a file into a list of dict records. Raises ValueError on bad input."""
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            with path.open(newline="", encoding="utf-8") as fh:
                return list(csv.DictReader(fh))
        if suffix == ".jsonl":
            with path.open(encoding="utf-8") as fh:
                return [json.loads(line) for line in fh if line.strip()]
        if suffix == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                raise ValueError(f"{path}: expected a JSON array of objects")
            return data
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: invalid JSON ({exc})") from exc
    raise ValueError(f"Unsupported file type: {suffix}")


def _type_name(v: Any) -> str:
    if v is None or v == "":
        return "null"
    return type(v).__name__


def profile(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Return row count and per-column observed types / null counts."""
    cols: dict[str, dict[str, Any]] = {}
    for r in records:
        for k, v in r.items():
            c = cols.setdefault(k, {"types": set(), "nulls": 0})
            t = _type_name(v)
            c["types"].add(t)
            c["nulls"] += t == "null"
    return {"rows": len(records),
            "schema": {k: {"types": sorted(v["types"]), "nulls": v["nulls"]} for k, v in cols.items()}}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("paths", nargs="+", type=Path)
    a = p.parse_args(argv)
    rc = 0
    for path in a.paths:
        try:
            rep = profile(read_records(path))
            log.info("%s: %d rows", path, rep["rows"])
            for col, info in rep["schema"].items():
                log.info("  %-18s types=%s nulls=%d", col, info["types"], info["nulls"])
        except (OSError, ValueError) as exc:
            log.error("%s", exc)
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
