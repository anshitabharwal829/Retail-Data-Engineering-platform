"""Retry with exponential backoff, for transient errors only.

Transient: the connection dropped or timed out, MySQL is restarting, a deadlock or lock wait,
an HTTP 5xx or 429. These often pass if you wait. Permanent: wrong password, missing table, no
permission, bad SQL. Waiting cannot fix them, so they fail at once.

Waits 1 s, 2 s, 4 s: at most 3 retries (4 attempts).
"""

import functools
import socket
import time
from collections.abc import Callable
from typing import Any

import httpx
from sqlalchemy.exc import DBAPIError

# MySQL error codes worth another try
TRANSIENT_MYSQL_CODES = {
    1040,  # too many connections
    1053,  # server shutdown in progress
    1205,  # lock wait timeout
    1213,  # deadlock
    2002,  # can't connect (socket)
    2003,  # can't connect (TCP)
    2006,  # server has gone away
    2013,  # lost connection during query
    2055,  # lost connection (system error)
}


def mysql_code(error: BaseException) -> int | None:
    original = getattr(error, "orig", None)
    args = getattr(original, "args", ())
    return args[0] if args and isinstance(args[0], int) else None


def is_transient(error: BaseException) -> bool:
    if isinstance(error, DBAPIError):
        return error.connection_invalidated or mysql_code(error) in TRANSIENT_MYSQL_CODES
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code >= 500 or error.response.status_code == 429
    if isinstance(error, httpx.TransportError):  # connect errors, timeouts, dropped connections
        return True
    return isinstance(error, TimeoutError | ConnectionError | socket.timeout)


def call_with_retry[T](
    fn: Callable[[], T],
    *,
    retries: int = 3,
    base_delay: float = 1.0,
    on_retry: Callable[[int, float, BaseException], None] | None = None,
    transient: Callable[[BaseException], bool] = is_transient,
    sleep: Callable[[float], None] | None = None,
) -> T:
    """Call fn(); on a transient error wait base_delay * 2**n and try again, up to `retries` times."""
    wait = sleep or time.sleep
    attempt = 0
    while True:
        try:
            return fn()
        except Exception as error:
            if attempt >= retries or not transient(error):
                raise
            delay = base_delay * 2**attempt
            attempt += 1
            if on_retry:
                on_retry(attempt, delay, error)
            wait(delay)


def retry[T](retries: int = 3, base_delay: float = 1.0, on_retry: Callable[[int, float, BaseException], None] | None = None,
             ) -> Callable[[Callable[..., T]], Callable[..., T]]:
    """Decorator form: @retry() def fetch(...): ..."""

    def decorate(fn: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> T:
            return call_with_retry(lambda: fn(*args, **kwargs), retries=retries, base_delay=base_delay, on_retry=on_retry)

        return wrapper

    return decorate
