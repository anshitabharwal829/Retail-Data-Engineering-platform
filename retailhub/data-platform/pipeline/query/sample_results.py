"""Save the business questions' answers as markdown, for the README (phase B9).

    docker compose run --rm -T -v ./docs:/docs pipeline python -m pipeline.query.sample_results --output-dir /docs/sample-results

Runs every statement in sql/*.sql whose comment has a `Sample: <name>` line, on the lake, and
writes the results to <output-dir>/<name>.md, one table per statement, with the date and the
batch they came from. Email addresses are replaced with ***@example.com wherever they appear
(the data is synthetic, but a results file is meant to be shared).
"""

import argparse
import re
import sys
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from pipeline.common import storage
from pipeline.common.config import load_settings
from pipeline.query.duckdb_engine import DuckDBEngine, split_statements

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"
SAMPLE = re.compile(r"^Sample:\s*(\w+)\s*$", re.MULTILINE)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
QUESTIONS = {
    "revenue_by_month": "Question 1: revenue by day, month and city",
    "top_products": "Question 2: top products and categories",
    "top_customers": "Question 3: most frequent customers",
    "payment_failure_rates": "Question 4: payment failure percentage",
    "cancelled_returned": "Question 5: cancelled and returned orders",
    "low_inventory": "Question 6: low inventory",
    "monthly_growth": "Question 7: month-over-month growth",
}


def cell(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return f"{value:,}"
    if isinstance(value, int):
        return f"{value:,}" if abs(value) >= 10000 else str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return EMAIL.sub("***@example.com", str(value)).replace("|", "\\|")


def table(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "_(no rows)_"
    columns = list(rows[0])
    lines = ["| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    lines += ["| " + " | ".join(cell(r[c]) for c in columns) + " |" for r in rows]
    return "\n".join(lines)


def describe(comment: str) -> tuple[str, str]:
    """The comment's question text, and its R14 line."""
    lines = [ln for ln in comment.splitlines() if not SAMPLE.match(ln)]
    rule = next((ln for ln in lines if "R14" in ln and ("Applies" in ln or "NOT apply" in ln)), "")
    text = " ".join(ln for ln in lines if ln != rule)
    return text, rule


def collect(sql_dir: Path) -> dict[str, list[tuple[str, str, str]]]:
    """name -> [(source file, comment, statement)], in file order."""
    samples: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for path in sorted(sql_dir.glob("*.sql")):
        for comment, statement in split_statements(path.read_text(encoding="utf-8")):
            for name in SAMPLE.findall(comment):
                samples[name].append((path.name, comment, statement))
    return samples


def write_samples(lake_dir: Path, output_dir: Path, sql_dir: Path = SQL_DIR, today: date | None = None) -> list[Path]:
    engine = DuckDBEngine(lake_dir)
    build = storage.current_build(lake_dir / "analytics/enriched-orders")
    batch = storage.read_manifest(build)["batch_id"] if build else "unknown"
    output_dir.mkdir(parents=True, exist_ok=True)
    written = []
    try:
        for name, statements in collect(sql_dir).items():
            parts = [f"# {QUESTIONS.get(name, name)}", "",
                     f"Generated {(today or datetime.now(UTC).date()).isoformat()} from the lake's batch `{batch}` with DuckDB "
                     "(`python -m pipeline.query.sample_results`). Amounts are ₹; dates are Indian (IST) dates. "
                     "Email addresses, if any, are shown as `***@example.com`."]
            for source, comment, statement in statements:
                text, rule = describe(comment)
                parts += ["", f"## {text}", "", f"From `sql/{source}`. {rule}".rstrip(), "", "```sql", statement, "```", "",
                          table(engine.query(statement))]
            path = output_dir / f"{name}.md"
            path.write_text("\n".join(parts) + "\n", encoding="utf-8")
            written.append(path)
    finally:
        engine.close()
    return written


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-dir", type=Path, default=settings.lake_dir)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--sql-dir", type=Path, default=SQL_DIR)
    args = parser.parse_args(argv)
    for path in write_samples(args.lake_dir, args.output_dir, args.sql_dir):
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
