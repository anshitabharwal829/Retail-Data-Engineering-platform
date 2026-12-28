"""Where landed files go, and the manifest written next to them.

    landing/<dataset>/ingest_date=YYYY-MM-DD/batch_id=<YYYYMMDDTHHMMSSZ>-<run>/<file>
                                                                          /_manifest.json

The batch folder keeps every run: two runs on one day (an incremental after a full load, or the
dirty files after the clean ones) never overwrite each other. Raw data, once landed, is never
changed or replaced. The manifest says what the batch holds: source, row count, SHA-256, schema
findings and, for database extracts, the watermark range.
"""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def batch_dir(landing_dir: Path, dataset: str, started: datetime, run_id: str) -> Path:
    stamp = started.astimezone(UTC)  # the batch ends with the run id's last 8 characters, its random part
    return landing_dir / dataset / f"ingest_date={stamp:%Y-%m-%d}" / f"batch_id={stamp:%Y%m%dT%H%M%SZ}-{run_id[-8:]}"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json_atomic(path: Path, data: Any) -> None:
    """Write to a temporary file and rename it: a crash never leaves half a file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    partial.replace(path)


def write_manifest(directory: Path, manifest: dict[str, Any]) -> Path:
    path = directory / "_manifest.json"
    write_json_atomic(path, manifest)
    return path
