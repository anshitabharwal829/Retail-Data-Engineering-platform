"""Shared helpers: logging, .env config, retry."""
from __future__ import annotations

import logging
import os
import random
import time
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

from dotenv import load_dotenv

F = TypeVar("F", bound=Callable[..., Any])


class ConfigError(RuntimeError):
    """Raised when required configuration is missing."""


def get_logger(name: str) -> logging.Logger:
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=os.getenv("LOG_LEVEL", "INFO"),
            format="%(asctime)s %(levelname)s %(name)s - %(message)s",
        )
    return logging.getLogger(name)


def load_env() -> None:
    """Load .env from the working directory (no-op if absent)."""
    load_dotenv()


def require_env(*names: str) -> dict[str, str]:
    """Return the named env vars, raising ConfigError listing any missing."""
    missing = [n for n in names if not os.getenv(n)]
    if missing:
        raise ConfigError(
            f"Missing required environment variables: {', '.join(missing)}. "
            "Copy .env.example to .env and fill them in."
        )
    return {n: os.environ[n] for n in names}


def retry(
    attempts: int = 4,
    base_delay: float = 0.5,
    exceptions: tuple[type[BaseException], ...] = (Exception,),
) -> Callable[[F], F]:
    """Retry with exponential backoff + jitter on the given exceptions."""

    def deco(fn: F) -> F:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            log = get_logger(fn.__module__)
            for i in range(1, attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except exceptions as exc:
                    if i == attempts:
                        log.error("%s failed after %d attempts: %s", fn.__name__, i, exc)
                        raise
                    delay = base_delay * 2 ** (i - 1) * (1 + random.random() * 0.1)
                    log.warning("%s attempt %d/%d failed (%s); retrying in %.2fs",
                                fn.__name__, i, attempts, exc, delay)
                    time.sleep(delay)

        return wrapper  # type: ignore[return-value]

    return deco
