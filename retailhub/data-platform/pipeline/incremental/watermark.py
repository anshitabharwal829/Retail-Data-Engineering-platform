"""How far each dataset has been processed: the watermark store (phase B11).

    <lake>/state/watermarks.json
    {
      "customers": {
        "last_watermark": "2026-12-22T14:30:00.000000Z",   newest updated_at in processed/customers
        "last_batch": "ingest_date=2026-12-28/batch_id=20261228T104959Z-e0c16514",   newest raw batch read
        "last_run_id": "20261228-104959-e0c16514",
        "last_run_at": "2026-12-28T10:49:59.664775Z",
        "rows_processed": 519,                              rows that run read (0: nothing new)
        "mode": "full"
      },
      …
    }

The rules:

- No watermark for a dataset: a full load (everything in raw/).
- A watermark: an incremental run reads only raw batches landed after last_batch, and of their
  rows only those with updated_at > last_watermark. The MySQL extractor asks the database for
  the same: WHERE updated_at > last_watermark.
- The store moves only when the whole pipeline run has succeeded (runner.py calls save() last).
  A run that fails anywhere leaves it as it was, so the next run reads the same records again;
  cleaning deduplicates on the business key, so reading them twice changes nothing.
- The file is replaced atomically (written to a temporary file, then renamed): it is either the
  old store or the new one, never half of each.
"""

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pipeline.common.landing import write_json_atomic

TS = "%Y-%m-%dT%H:%M:%S.%fZ"
STATE_FILE = Path("state") / "watermarks.json"


@dataclass(frozen=True)
class Watermark:
    last_watermark: str | None
    last_batch: str | None
    last_run_id: str
    last_run_at: str
    rows_processed: int
    mode: str = "full"

    @property
    def since(self) -> datetime | None:
        """last_watermark as a naive UTC datetime (how the database and Spark compare it)."""
        return parse(self.last_watermark)


def parse(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.strptime(value, TS) if "." in value else datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


def format_ts(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value.strftime(TS)


def batch_key(batch: str | Path) -> tuple[str, str]:
    """A raw batch folder as (ingest_date=…, batch_id=…): batch ids start with their UTC time, so these sort by time."""
    parts = Path(batch).parts
    return parts[-2], parts[-1]


def relative_batch(batch: Path) -> str:
    return f"{batch.parent.name}/{batch.name}"


class WatermarkStore:
    def __init__(self, lake_dir: Path) -> None:
        self.path = lake_dir / STATE_FILE

    def load(self) -> dict[str, Watermark]:
        if not self.path.is_file():
            return {}
        data: dict[str, dict[str, Any]] = json.loads(self.path.read_text(encoding="utf-8"))
        return {name: Watermark(**entry) for name, entry in data.items()}

    def get(self, dataset: str) -> Watermark | None:
        return self.load().get(dataset)

    def exists(self) -> bool:
        return self.path.is_file()

    def save(self, updates: dict[str, Watermark]) -> None:
        """Merge these datasets' new watermarks into the store, in one atomic replace."""
        marks = self.load()
        marks.update(updates)
        write_json_atomic(self.path, {name: asdict(mark) for name, mark in sorted(marks.items())})

    def reset(self) -> bool:
        """Forget every watermark: the next run is a full load. True if there was a store."""
        if not self.path.is_file():
            return False
        self.path.unlink()
        return True
