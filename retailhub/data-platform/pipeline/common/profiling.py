"""Read a source file once and describe it against its catalog entry, without changing it.

Used by file ingestion (to report what landed) and by the catalog's validation tool. The result
has structured findings (missing and extra columns, per-column type, NULL and allowed-value
counts) and readable warnings and errors.
"""

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pipeline.catalog import DatasetEntry
from pipeline.common.schemas import ColumnProfile

# Bytes that are not UTF-8 come back as lone surrogates with errors="surrogateescape"
_NOT_UTF8 = re.compile("[\udc80-\udcff]")
# UTF-8 read as Windows-1252: "é" becomes "Ã©", "’" becomes "â€™"
_MOJIBAKE = re.compile("Ã[\u00a0-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc"
                       "\u2013\u2014\u2018-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122]|â€")


@dataclass
class Profile:
    rows: int = 0
    columns: list[str] = field(default_factory=list)  # as found in the file
    missing_columns: list[str] = field(default_factory=list)  # required by the catalog, not in the file
    extra_columns: list[str] = field(default_factory=list)  # in the file, not in the catalog
    optional_present: list[str] = field(default_factory=list)  # optional catalog columns the file has
    warnings: list[str] = field(default_factory=list)  # structure, types, encoding
    errors: list[str] = field(default_factory=list)  # the file cannot be read as its format
    column_profiles: dict[str, ColumnProfile] = field(default_factory=dict)
    not_utf8_rows: int = 0
    mojibake_rows: int = 0

    def text_checks(self, text: str) -> None:
        if _NOT_UTF8.search(text):
            self.not_utf8_rows += 1
        elif _MOJIBAKE.search(text):
            self.mojibake_rows += 1

    def add_values(self, entry: DatasetEntry, values: dict[str, Any]) -> None:
        for name, value in values.items():
            profile = self.column_profiles.get(name)
            if profile is None:
                column = entry.column(name)
                profile = self.column_profiles[name] = ColumnProfile(
                    expected=column.type if column else None,
                    nullable=column.nullable if column else True,
                    allowed=frozenset(column.allowed) if column and column.allowed is not None else None,
                )
            profile.add(value)

    def compare_columns(self, entry: DatasetEntry, found: list[str], noun: str) -> None:
        self.missing_columns = [c.name for c in entry.columns if c.name not in found and not c.optional]
        self.extra_columns = [name for name in found if entry.column(name) is None]
        self.optional_present = [c.name for c in entry.columns if c.optional and c.name in found]
        if self.missing_columns:
            self.warnings.append(f"missing {noun}: {', '.join(self.missing_columns)}")
        if self.extra_columns:
            self.warnings.append(f"unexpected {noun}: {', '.join(self.extra_columns)}")

    def finish(self) -> None:
        if self.not_utf8_rows:
            self.warnings.append(f"{self.not_utf8_rows:,} rows hold bytes that are not UTF-8 (landed as they are)")
        if self.mojibake_rows:
            self.warnings.append(f"{self.mojibake_rows:,} rows look like mojibake (UTF-8 read as Windows-1252)")
        for name, profile in self.column_profiles.items():
            if profile.expected and profile.mismatches:
                self.warnings.append(f"{name}: {profile.mismatches:,} values are not {profile.expected} "
                                     f"(the data looks like {profile.inferred})")

    def types(self) -> dict[str, dict[str, Any]]:
        return {name: p.as_dict() for name, p in self.column_profiles.items()}


def profile_csv(path: Path, entry: DatasetEntry) -> Profile:
    profile = Profile()
    with path.open(encoding="utf-8", errors="surrogateescape", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header is None:
            profile.warnings.append("empty file: no header row")
            return profile
        profile.columns = header
        profile.compare_columns(entry, header, "columns")
        wrong_width = 0
        for row in reader:
            profile.rows += 1
            if len(row) != len(header):
                wrong_width += 1
            profile.text_checks(",".join(row))
            profile.add_values(entry, dict(zip(header, row, strict=False)))
    if wrong_width:
        profile.warnings.append(f"{wrong_width:,} rows have a different number of fields from the header")
    if profile.rows == 0:
        profile.warnings.append("no data rows (header only)")
    profile.finish()
    return profile


class _Records:
    """Collects which fields JSON records have, for JSON and JSON lines."""

    def __init__(self) -> None:
        self.fields: list[str] = []
        self.seen: set[str] = set()
        self.missing: dict[str, int] = {}

    def add(self, entry: DatasetEntry, record: dict[str, Any]) -> None:
        for name in record:
            if name not in self.seen:
                self.seen.add(name)
                self.fields.append(name)
        for column in entry.columns:
            if column.name not in record and not column.optional:
                self.missing[column.name] = self.missing.get(column.name, 0) + 1

    def report(self, entry: DatasetEntry, profile: Profile, rows: int) -> None:
        catalog_order = [c for c in entry.column_names if c in self.seen]
        profile.columns = catalog_order + [f for f in self.fields if f not in catalog_order]
        profile.compare_columns(entry, profile.columns, "fields")
        # A field present in only some records: missing from the rest
        for name, count in self.missing.items():
            if count < rows:
                profile.warnings.append(f"{count:,} records have no {name} field")


def profile_json(path: Path, entry: DatasetEntry) -> Profile:
    profile = Profile()
    text = path.read_text(encoding="utf-8", errors="surrogateescape")
    if not text.strip():
        profile.warnings.append("empty file")
        return profile
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        profile.errors.append(f"not valid JSON: {error}")
        return profile
    if not isinstance(data, list):
        profile.errors.append(f"expected a JSON array of objects, found {type(data).__name__}")
        return profile
    records = _Records()
    not_objects = 0
    for record in data:
        if not isinstance(record, dict):
            not_objects += 1
            continue
        profile.rows += 1
        records.add(entry, record)
        profile.text_checks(json.dumps(record, ensure_ascii=False))
        profile.add_values(entry, record)
    if not_objects:
        profile.warnings.append(f"{not_objects:,} array items are not objects")
    if profile.rows == 0:
        profile.warnings.append("no records (empty array)")
    else:
        records.report(entry, profile, profile.rows)
    profile.finish()
    return profile


def profile_jsonl(path: Path, entry: DatasetEntry) -> Profile:
    profile = Profile()
    records = _Records()
    bad_lines: list[int] = []
    last = ""
    with path.open(encoding="utf-8", errors="surrogateescape") as handle:
        for number, line in enumerate(handle, start=1):
            last = line
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                bad_lines.append(number)
                continue
            if not isinstance(record, dict):
                bad_lines.append(number)
                continue
            profile.rows += 1
            records.add(entry, record)
            profile.text_checks(line)
            profile.add_values(entry, record)
    if bad_lines:
        shown = ", ".join(map(str, bad_lines[:5])) + (" …" if len(bad_lines) > 5 else "")
        profile.warnings.append(f"{len(bad_lines):,} lines are not a JSON object (truncated or broken), lines {shown}")
    if last and not last.endswith("\n"):
        profile.warnings.append("the last line has no newline: the file may have been cut off")
    if profile.rows == 0 and not bad_lines:
        profile.warnings.append("empty file")
    if profile.rows:
        records.report(entry, profile, profile.rows)
    profile.finish()
    return profile


PROFILERS = {"csv": profile_csv, "json": profile_json, "jsonl": profile_jsonl}


def profile_file(path: Path, entry: DatasetEntry) -> Profile:
    return PROFILERS[entry.format](path, entry)
