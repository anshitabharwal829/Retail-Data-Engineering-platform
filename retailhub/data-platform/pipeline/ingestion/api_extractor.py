"""Extract the product catalogue through the shop's public API (phase B2, optional path).

    docker compose run --rm pipeline python -m pipeline.ingestion.api_extractor
    docker compose run --rm pipeline python -m pipeline.ingestion.api_extractor --base-url http://backend:8000

Pages through GET /api/v1/products (cursor pagination, up to 60 per page) and lands the items,
as the API returned them, in lake/raw/products_api/ingest_date=…/batch_id=…/products.json.

Compared with the database extract of products, the API is what a shopper sees: only active
products, today's price after any sale (as a string), a rating, and no stock count or
updated_at. So it cannot be loaded incrementally, and it is a different view of the same data,
not a copy of it. Each page is retried on 5xx, 429, timeouts and dropped connections.
"""

import argparse
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from pipeline.common.config import load_settings
from pipeline.common.lake import ensure_lake
from pipeline.common.landing import batch_dir, iso, sha256, utc_now, write_manifest
from pipeline.common.logging_utils import JobLogger, record_run
from pipeline.common.report import duration, summary_table
from pipeline.common.retry import call_with_retry

JOB = "api_extractor"
DATASET = "products_api"
PAGE_SIZE = 60  # the API's maximum
MAX_PAGES = 1000  # stops a server that keeps returning a cursor


def fetch_all(client: httpx.Client, log: JobLogger, sleep: Callable[[float], None] | None = None) -> tuple[list[dict[str, Any]], int]:
    items: list[dict[str, Any]] = []
    cursor: str | None = None
    pages = 0

    def on_retry(attempt: int, delay: float, error: BaseException) -> None:
        log.warning(f"Transient error, retry {attempt} of 3 in {delay:.0f}s: {error}", dataset=DATASET, page=pages + 1)

    while pages < MAX_PAGES:
        params: dict[str, Any] = {"limit": PAGE_SIZE, "sort": "newest"}
        if cursor:
            params["cursor"] = cursor

        def get_page(params: dict[str, Any] = params) -> dict[str, Any]:
            response = client.get("/api/v1/products", params=params)
            response.raise_for_status()
            page: dict[str, Any] = response.json()
            return page

        page = call_with_retry(get_page, on_retry=on_retry, sleep=sleep)
        pages += 1
        items.extend(page.get("items", []))
        cursor = page.get("next_cursor")
        if not cursor:
            break
    else:
        raise RuntimeError(f"stopped after {MAX_PAGES} pages: the API keeps returning a next_cursor")
    return items, pages


def extract(client: httpx.Client, output_dir: Path, log: JobLogger, sleep: Callable[[float], None] | None = None) -> tuple[Path, int, int]:
    started_at = utc_now()
    items, pages = fetch_all(client, log, sleep)
    target_dir = batch_dir(output_dir, DATASET, started_at, log.run_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "products.json"
    partial = target.with_name(target.name + ".partial")
    partial.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    partial.replace(target)
    write_manifest(target_dir, {
        "job_name": JOB, "run_id": log.run_id, "dataset": DATASET, "mode": "full", "source": f"{client.base_url}api/v1/products",
        "file": target.name, "rows": len(items), "pages": pages, "bytes": target.stat().st_size, "sha256": sha256(target),
        "started_at": iso(started_at), "finished_at": iso(utc_now()),
    })
    return target, len(items), pages


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default=settings.api_base_url)
    parser.add_argument("--output-dir", type=Path, default=settings.raw_dir)
    args = parser.parse_args(argv)

    if args.output_dir == settings.raw_dir:
        ensure_lake(settings.data_dir)
    log = JobLogger(JOB, log_dir=settings.logs_dir)
    started = time.monotonic()
    try:
        with httpx.Client(base_url=args.base_url, timeout=httpx.Timeout(10.0)) as client:
            target, rows, pages = extract(client, args.output_dir, log)
    except Exception as error:
        log.error(f"API extraction failed: {error.__class__.__name__}: {error}", dataset=DATASET, exc_info=True)
        record_run(settings.logs_dir, log, "FAILED", error=str(error))
        log.close()
        return 1
    seconds = time.monotonic() - started
    log.info(f"Landed {rows:,} products from {pages} pages", dataset=DATASET, rows=rows, pages=pages,
             path=str(target), duration_seconds=round(seconds, 2))
    print(summary_table("API Extraction Summary", ["Dataset", "Rows", "Pages", "Output path", "Duration"],
                        [[DATASET, f"{rows:,}", str(pages), str(target.relative_to(args.output_dir)), duration(seconds)]], right=(1, 2, 4)))
    record_run(settings.logs_dir, log, "OK", base_url=args.base_url, rows=rows, pages=pages, path=str(target))
    log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
