"""Fetch products from a paginated REST API with retry on transient failures."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import requests

from ingestion.common import ConfigError, get_logger, load_env, require_env, retry

log = get_logger("api_extractor")


class TransientAPIError(RuntimeError):
    """5xx or network failure worth retrying."""


def fetch_page(base_url: str, page: int, page_size: int, timeout: float = 10.0,
               attempts: int = 4, base_delay: float = 0.5) -> dict[str, Any]:
    @retry(attempts=attempts, base_delay=base_delay, exceptions=(TransientAPIError,))
    def _get() -> dict[str, Any]:
        try:
            r = requests.get(f"{base_url.rstrip('/')}/products",
                             params={"page": page, "page_size": page_size}, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            raise TransientAPIError(str(exc)) from exc
        if r.status_code >= 500:
            raise TransientAPIError(f"HTTP {r.status_code}")
        r.raise_for_status()  # 4xx: not retried
        return r.json()

    return _get()


def fetch_all_products(base_url: str, page_size: int = 50, attempts: int = 4,
                       base_delay: float = 0.5) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page = 1
    while True:
        data = fetch_page(base_url, page, page_size, attempts=attempts, base_delay=base_delay)
        items.extend(data["items"])
        log.info("fetched page %d (%d items so far)", page, len(items))
        if not data["has_next"]:
            return items
        page += 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("data_out/products_api.json"))
    a = p.parse_args(argv)
    load_env()
    try:
        c = require_env("API_BASE_URL")
        items = fetch_all_products(c["API_BASE_URL"], int(os.getenv("API_PAGE_SIZE", "50")),
                                   int(os.getenv("API_MAX_RETRIES", "4")))
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(items, indent=2), encoding="utf-8")
        log.info("wrote %d products -> %s", len(items), a.out)
    except ConfigError as exc:
        log.error("%s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001
        log.error("API extraction failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
