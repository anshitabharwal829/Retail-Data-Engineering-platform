"""Extract the orders table from MySQL to CSV using a connection pool."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

from ingestion.common import ConfigError, get_logger, load_env, require_env, retry

log = get_logger("mysql_extractor")


def create_pool(pool_size: int | None = None) -> Any:
    """Build a MySQLConnectionPool from .env settings."""
    from mysql.connector import pooling

    load_env()
    import os
    c = require_env("MYSQL_HOST", "MYSQL_PORT", "MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD")
    size = pool_size or int(os.getenv("MYSQL_POOL_SIZE", "3"))
    return pooling.MySQLConnectionPool(
        pool_name="retail_pool", pool_size=size,
        host=c["MYSQL_HOST"], port=int(c["MYSQL_PORT"]), database=c["MYSQL_DATABASE"],
        user=c["MYSQL_USER"], password=c["MYSQL_PASSWORD"],
    )


@retry(attempts=3, base_delay=1.0, exceptions=(OSError, ConnectionError))
def get_connection(pool: Any) -> Any:
    return pool.get_connection()


def extract_orders(pool: Any, out_path: Path, batch_size: int = 1000) -> int:
    """Stream orders from MySQL into a CSV; returns the number of rows written."""
    conn = get_connection(pool)
    rows = 0
    try:
        cur = conn.cursor()
        cur.execute("SELECT order_id, customer_id, product_id, quantity, order_amount, "
                    "order_status, order_timestamp FROM orders ORDER BY order_id")
        header = [d[0] for d in cur.description]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(header)
            while True:
                batch = cur.fetchmany(batch_size)
                if not batch:
                    break
                w.writerows(batch)
                rows += len(batch)
        cur.close()
    finally:
        conn.close()  # returns the connection to the pool
    log.info("extracted %d orders -> %s", rows, out_path)
    return rows


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("datasets/orders/orders.csv"))
    a = p.parse_args(argv)
    try:
        extract_orders(create_pool(), a.out)
    except ConfigError as exc:
        log.error("%s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001
        log.error("MySQL extraction failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
