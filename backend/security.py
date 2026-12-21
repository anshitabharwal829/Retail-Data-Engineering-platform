"""Security headers, request logging and structured (JSON) logs for the whole site.

Implemented as a pure ASGI middleware so it also covers the mounted Flask store and the static React build.
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger("request")

# The React build uses inline style attributes (chart widths, colours), hence style-src 'unsafe-inline'.
# Scripts are strictly same-origin: no inline scripts, no eval.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'none'")
# Swagger UI / ReDoc load their JS and CSS from a CDN and use an inline bootstrap script.
DOCS_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net; "
            "worker-src 'self' blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
DOCS_PATHS = ("/docs", "/redoc")


def is_production() -> bool:
    return os.getenv("SITE_ENV", "development").lower() == "production"


def security_headers(path: str, production: bool) -> list[tuple[bytes, bytes]]:
    csp = DOCS_CSP if path.startswith(DOCS_PATHS) else CSP
    headers = {
        "Content-Security-Policy": csp,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }
    if production:  # only meaningful (and only safe) when the site is served over HTTPS
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return [(k.lower().encode(), v.encode()) for k, v in headers.items()]


class SecurityMiddleware:
    """Adds security headers + X-Request-ID and writes one structured log line per request."""

    def __init__(self, app: ASGIApp, production: bool | None = None) -> None:
        self.app = app
        self.production = is_production() if production is None else production

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rid = uuid.uuid4().hex[:12]
        start = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                present = {k.lower() for k, _ in message["headers"]}
                extra = [h for h in security_headers(scope["path"], self.production) if h[0] not in present]
                message["headers"] = [*message["headers"], *extra, (b"x-request-id", rid.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            ms = round((time.perf_counter() - start) * 1000, 1)
            log.info("%s %s %s %sms", scope["method"], scope["path"], status, ms, extra={"fields": {
                "request_id": rid, "method": scope["method"], "path": scope["path"], "status": status, "ms": ms}})


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname,
                               "logger": record.name, "msg": record.getMessage()}
        out.update(getattr(record, "fields", {}))
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def configure_logging() -> None:
    """JSON lines by default in production (easy to grep, free), plain text in development.

    Override with LOG_FORMAT=json|text and LOG_LEVEL."""
    fmt = os.getenv("LOG_FORMAT") or ("json" if is_production() else "text")
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter() if fmt == "json"
                         else logging.Formatter("%(asctime)s %(levelname)s %(name)s - %(message)s"))
    root.addHandler(handler)
    root.setLevel(os.getenv("LOG_LEVEL", "INFO"))
