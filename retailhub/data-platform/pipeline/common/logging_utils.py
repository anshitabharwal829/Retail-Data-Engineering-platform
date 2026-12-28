"""Structured JSON logs: one JSON object per line, on stderr and in a log file (phases B2, B10).

Every entry has the same fields first, then any passed with it (input_count, duration_seconds, ...):

    {"timestamp": "2026-12-28T10:30:45.123Z", "level": "INFO", "job": "clean_orders",
     "run_id": "20261228-103045-3f9a1c2e", "dataset": "orders", "message": "Cleaned", "input_count": 21179, …}

run_id is one per run (`python -m pipeline` gives every job of a pipeline run the same one, so all
its lines can be found together). A full traceback goes to the log file only; the console line
gets the exception's type and message.
"""

import json
import logging
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_RESERVED = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


REQUIRED_FIELDS = ("timestamp", "level", "job", "run_id", "dataset", "message")


def new_run_id(now: datetime | None = None) -> str:
    """20261228-103045-3f9a1c2e: when it started (UTC), then 8 random hex characters."""
    return f"{(now or datetime.now(UTC)):%Y%m%d-%H%M%S}-{secrets.token_hex(4)}"


class JsonFormatter(logging.Formatter):
    def __init__(self, traceback: bool = True) -> None:
        super().__init__()
        self.traceback = traceback  # the full trace in the file; the console gets one line

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "level": record.levelname,
            "job": getattr(record, "job", None),
            "run_id": getattr(record, "run_id", None),
            "dataset": getattr(record, "dataset", None),
            "message": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _RESERVED and key not in entry:
                entry[key] = value
        if record.exc_info and record.exc_info[1] is not None:
            error = record.exc_info[1]
            entry["error_type"] = type(error).__name__
            if self.traceback:
                entry["traceback"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str, ensure_ascii=False)


class JobLogger:
    """log.info("Landed 519 rows", dataset="customers", rows=519)"""

    def __init__(self, job_name: str, run_id: str | None = None, stream: Any = None, log_dir: Path | None = None,
                 log_file: Path | None = None) -> None:
        """Logs go to stderr, and to log_file, or with log_dir to log_dir/<job_name>/<UTC date>.jsonl."""
        self.job_name = job_name
        self.run_id = run_id or new_run_id()
        self.started_at = datetime.now(UTC)
        self.log_file: Path | None = None
        self._logger = logging.getLogger(f"pipeline.{job_name}.{self.run_id}")
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = True  # so pytest's caplog sees it too
        if not self._logger.handlers:
            console = logging.StreamHandler(stream or sys.stderr)
            console.setFormatter(JsonFormatter(traceback=False))
            self._logger.addHandler(console)
            if log_file is None and log_dir is not None:
                log_file = log_dir / job_name / f"{self.started_at:%Y-%m-%d}.jsonl"
            if log_file is not None:
                self.log_file = log_file
                log_file.parent.mkdir(parents=True, exist_ok=True)
                to_file = logging.FileHandler(log_file, encoding="utf-8")
                to_file.setFormatter(JsonFormatter(traceback=True))
                self._logger.addHandler(to_file)

    def close(self) -> None:
        for handler in list(self._logger.handlers):
            handler.close()
            self._logger.removeHandler(handler)

    def _log(self, level: int, message: str, dataset: str | None, exc_info: bool, fields: dict[str, Any]) -> None:
        extra = {"run_id": self.run_id, "job": self.job_name, "dataset": dataset, **fields}
        self._logger.log(level, message, extra=extra, exc_info=exc_info)

    def info(self, message: str, dataset: str | None = None, **fields: Any) -> None:
        self._log(logging.INFO, message, dataset, False, fields)

    def warning(self, message: str, dataset: str | None = None, **fields: Any) -> None:
        self._log(logging.WARNING, message, dataset, False, fields)

    def error(self, message: str, dataset: str | None = None, exc_info: bool = False, **fields: Any) -> None:
        self._log(logging.ERROR, message, dataset, exc_info, fields)

    def log(self, level: str, message: str, dataset: str | None = None, **fields: Any) -> None:
        """log.log("INFO", "Cleaning completed", dataset="orders", input_count=21179)"""
        self._log(getattr(logging, level.upper()), message, dataset, False, fields)


StructuredLogger = JobLogger  # the name used in the B10 plan


def record_run(log_dir: Path, log: JobLogger, status: str, **details: Any) -> None:
    """One line per job run in log_dir/runs.jsonl: the audit trail of what ran, when, and how it ended."""
    log_dir.mkdir(parents=True, exist_ok=True)
    finished = datetime.now(UTC)
    entry = {
        "run_id": log.run_id, "job_name": log.job_name, "status": status,
        "started_at": log.started_at.strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "finished_at": finished.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "duration_seconds": round((finished - log.started_at).total_seconds(), 2), **details,
        "log_file": str(log.log_file) if log.log_file else None,
    }
    with (log_dir / "runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, default=str, ensure_ascii=False) + "\n")
