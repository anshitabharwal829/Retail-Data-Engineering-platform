"""Type checks for values read from source files, against the catalog's column definitions.

The schemas themselves live in the catalog (pipeline/catalog/schemas.yaml); this module only
decides whether a value fits a type, and profiles a column's values. Nothing here changes data.
"""

import re
from dataclasses import dataclass, field
from typing import Any

# Type names used in the catalog and in what is inferred from the data
BOOLEAN, INTEGER, DECIMAL, TIMESTAMP, OBJECT, STRING = "boolean", "integer", "decimal", "timestamp", "object", "string"
NARROWEST_FIRST = [BOOLEAN, INTEGER, DECIMAL, TIMESTAMP, OBJECT, STRING]

_INTEGER = re.compile(r"-?\d+")
_DECIMAL = re.compile(r"-?\d+(\.\d+)?")
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:\d{2})")
_BOOLEAN = {"0", "1", "true", "false"}


def matches(value: Any, kind: str) -> bool:
    """Does a non-empty value fit the type? CSV values are text; JSON ones keep their own types."""
    if kind == STRING:
        return True
    if isinstance(value, dict | list):
        return kind == OBJECT
    if kind == OBJECT:
        return False
    if isinstance(value, bool):
        return kind == BOOLEAN
    if isinstance(value, int):
        return kind in (INTEGER, DECIMAL) or (kind == BOOLEAN and value in (0, 1))
    if isinstance(value, float):
        return kind == DECIMAL
    if not isinstance(value, str):
        return False
    if kind == BOOLEAN:
        return value.lower() in _BOOLEAN
    if kind == INTEGER:
        return _INTEGER.fullmatch(value) is not None
    if kind == DECIMAL:
        return _DECIMAL.fullmatch(value) is not None
    if kind == TIMESTAMP:
        return _TIMESTAMP.fullmatch(value) is not None
    return False


@dataclass
class ColumnProfile:
    """What a column holds: its inferred type, and values that break the catalog's definition."""

    expected: str | None  # None: the column is not in the catalog
    nullable: bool = True
    allowed: frozenset[str] | None = None
    values: int = 0
    nulls: int = 0
    mismatches: int = 0  # not of the expected type
    null_violations: int = 0  # empty in a NOT NULL column
    not_allowed: int = 0  # outside the allowed values
    not_allowed_examples: list[str] = field(default_factory=list)
    candidates: set[str] = field(default_factory=lambda: set(NARROWEST_FIRST))

    def add(self, value: Any) -> None:
        if value is None or value == "":
            self.nulls += 1
            if not self.nullable:
                self.null_violations += 1
            return
        self.values += 1
        if len(self.candidates) > 1:
            self.candidates = {kind for kind in self.candidates if matches(value, kind)} | {STRING}
        if self.expected and not matches(value, self.expected):
            self.mismatches += 1
        if self.allowed is not None and str(value) not in self.allowed:
            self.not_allowed += 1
            if len(self.not_allowed_examples) < 3 and str(value) not in self.not_allowed_examples:
                self.not_allowed_examples.append(str(value))

    @property
    def inferred(self) -> str:
        if not self.values:
            return "empty"
        return next(kind for kind in NARROWEST_FIRST if kind in self.candidates)

    def as_dict(self) -> dict[str, Any]:
        return {"expected": self.expected, "inferred": self.inferred, "values": self.values, "nulls": self.nulls,
                "type_mismatches": self.mismatches, "null_violations": self.null_violations, "not_allowed": self.not_allowed}
