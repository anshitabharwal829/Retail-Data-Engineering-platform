"""Structured JSON logs: one JSON object per line on stderr.

Every entry has run_id (one per job run, so all its lines can be found together), job_name,
dataset, level, message and timestamp, plus any fields passed with it (rows, duration_seconds, ...):

    {"run_id": "…", "job_name": "file_ingestion", "dataset": "customers", "level": "INFO",
     "message": "Landed 519 rows", "rows": 519, "duration_seconds": 0.3, "timestamp": "2026-12-28T10:00:00.123Z"}
"""

import json
import logging
import sys
import uuid
from datetime import UTC, datetime
from typing import Any

_RESERVED = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


def new_run_id() -> str:
    return str(uuid.uuid4())


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "run_id": getattr(record, "run_id", None),
            "job_name": getattr(record, "job_name", None),
            "dataset": getattr(record, "dataset", None),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _RESERVED and key not in entry:
                entry[key] = value
        entry["timestamp"] = datetime.fromtimestamp(record.created, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str, ensure_ascii=False)


class JobLogger:
    """log.info("Landed 519 rows", dataset="customers", rows=519)"""

    def __init__(self, job_name: str, run_id: str | None = None, stream: Any = None) -> None:
        self.job_name = job_name
        self.run_id = run_id or new_run_id()
        self._logger = logging.getLogger(f"pipeline.{job_name}.{self.run_id}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = True  # so pytest's caplog sees it too
        if not self._logger.handlers:
            handler = logging.StreamHandler(stream or sys.stderr)
            handler.setFormatter(JsonFormatter())
            self._logger.addHandler(handler)

    def _log(self, level: int, message: str, dataset: str | None, exc_info: bool, fields: dict[str, Any]) -> None:
        extra = {"run_id": self.run_id, "job_name": self.job_name, "dataset": dataset, **fields}
        self._logger.log(level, message, extra=extra, exc_info=exc_info)

    def info(self, message: str, dataset: str | None = None, **fields: Any) -> None:
        self._log(logging.INFO, message, dataset, False, fields)

    def warning(self, message: str, dataset: str | None = None, **fields: Any) -> None:
        self._log(logging.WARNING, message, dataset, False, fields)

    def error(self, message: str, dataset: str | None = None, exc_info: bool = False, **fields: Any) -> None:
        self._log(logging.ERROR, message, dataset, exc_info, fields)
