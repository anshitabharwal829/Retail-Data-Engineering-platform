"""SQL over the lake's Parquet files with DuckDB (phase B8).

    docker compose run --rm pipeline python -m pipeline.query                     # interactive shell
    docker compose run --rm -T pipeline python -m pipeline.query --file sql/revenue_analysis.sql
    docker compose run --rm -T pipeline python -m pipeline.query --sql "SELECT sale_date, total_revenue
        FROM read_parquet('data/lake/analytics/daily-sales/**/*.parquet') ORDER BY sale_date LIMIT 10"

Every processed and analytics dataset is a view under its catalog name (daily_sales, fact_sales,
customers, …), and read_parquet() works on any path. A path written 'data/lake/…' (as in the .sql
files) is read from --lake-dir, so the same SQL runs on the host and in the container.

In the shell: end a statement with ';'. `.tables` lists the views, `.quit` or `exit` leaves.
Exit code 1 if a statement fails (in --file or --sql mode).
"""

import argparse
import sys
from pathlib import Path

import duckdb

from pipeline.common.config import load_settings
from pipeline.query.duckdb_engine import DuckDBEngine, split_statements

MAX_ROWS = 50


def show(engine: DuckDBEngine, sql: str, title: str = "") -> None:
    if title:
        print("\n" + "\n".join(f"-- {line}" for line in title.splitlines()))
    relation = engine.conn.sql(engine.localize(sql))
    if relation is None:  # SET, CREATE, … return no rows
        print("OK")
        return
    relation.show(max_rows=MAX_ROWS, max_width=200)


def print_tables(engine: DuckDBEngine) -> None:
    if not engine.tables:
        print(f"No Parquet datasets in {engine.lake_dir}: run the pipeline first (python -m pipeline --all).")
        return
    print(f"Tables in {engine.lake_dir} (each one a view over read_parquet):")
    width = max(len(t.name) for t in engine.tables)
    for table in engine.tables:
        parts = f"  partitioned by {', '.join(table.partition_by)}" if table.partition_by else ""
        print(f"  {table.name:<{width}}  {table.layer:<9}  {table.folder}{parts}")


def run_text(engine: DuckDBEngine, text: str) -> int:
    failed = 0
    for title, statement in split_statements(text):
        try:
            show(engine, statement, title)
        except duckdb.Error as error:
            failed += 1
            print(f"ERROR: {error}")
    return 1 if failed else 0


def shell(engine: DuckDBEngine) -> int:
    print_tables(engine)
    print("\nEnd a statement with ';'. .tables lists the tables; .quit or exit leaves.")
    buffer: list[str] = []
    while True:
        try:
            line = input("duckdb> " if not buffer else "   ...> ")
        except EOFError:
            print()
            return 0
        command = line.strip()
        if not buffer and command.rstrip(";").lower() in (".quit", ".exit", "exit", "quit"):
            return 0
        if not buffer and command == ".tables":
            print_tables(engine)
            continue
        buffer.append(line)
        if command.endswith(";"):
            run_text(engine, "\n".join(buffer))
            buffer = []


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-dir", type=Path, default=settings.lake_dir)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--file", type=Path, help="run every statement in a .sql file")
    mode.add_argument("--sql", help="run one or more statements")
    args = parser.parse_args(argv)
    engine = DuckDBEngine(args.lake_dir)
    try:
        if args.file:
            return run_text(engine, args.file.read_text(encoding="utf-8"))
        if args.sql:
            return run_text(engine, args.sql)
        return shell(engine)
    finally:
        engine.close()


if __name__ == "__main__":
    sys.exit(main())
