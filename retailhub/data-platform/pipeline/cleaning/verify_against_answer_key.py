"""Check the cleaning output against the dirty generator's answer key, row by row (phase B5).

    docker compose run --rm pipeline python -m pipeline.cleaning.verify_against_answer_key \\
        --reject-dir /data/test-lake/rejected --answer-key /data/dirty/answer_key.json

The answer key lists every defect scripts.generate_dirty_data put in the files, with the row it is
on. For each one this checks the cleaning did what the key expects:

    rejected        the row is in rejected/ (found by source_file + source_row) with the right rule_id
    repaired        the row is in processed/ with encoding_repaired = true and the text the source meant (ENC01)
    recalculated    the order line is in processed/ with amount_recalculated = true and its original amount
    deduplicated    the business key is in processed/ once, and it is the later copy
    kept            a late event is in processed/, with its received_at
    mapped          the legacy inventory reached today's layout

and then the other way round: a rejected row the key does not list is a false positive, and each
dataset's processed row count must be what the key implies. Exit code 1 if anything is missed.
"""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from pipeline.common import storage
from pipeline.common.cleaning_rules import standardize_city
from pipeline.common.lake import latest_batch
from scripts.generate_dirty_data import accented

DATASET_OF = {"customers.csv": "customers", "products.json": "products", "orders.csv": "orders", "payments.csv": "payments",
              "inventory.csv": "inventory", "inventory_legacy.csv": "inventory", "events.jsonl": "events"}
KEYS = {"customers": ("customer_id",), "products": ("product_id",), "orders": ("order_id", "line_no"), "payments": ("payment_id",),
        "inventory": ("variant_id", "warehouse_id"), "events": ("event_id",)}
STATUS_RULE = {"orders.csv": "R05", "payments.csv": "R06"}


@dataclass
class Report:
    expected: Counter[str] = field(default_factory=Counter)  # by check: "rejected R05 (invalid_status)", …
    caught: Counter[str] = field(default_factory=Counter)
    missed: list[str] = field(default_factory=list)
    false_positives: list[str] = field(default_factory=list)
    counts: dict[str, tuple[int, int]] = field(default_factory=dict)  # dataset -> (expected valid rows, actual)

    @property
    def passed(self) -> bool:
        return not self.missed and not self.false_positives and all(a == b for a, b in self.counts.values())

    def render(self) -> str:
        width = max([len(k) for k in self.expected] + [10])
        lines = ["Answer Key Verification", "=======================", "",
                 f"{'expected handling':<{width}}  {'expected':>9}  {'caught':>9}  {'missed':>7}"]
        for check in sorted(self.expected):
            expected, caught = self.expected[check], self.caught[check]
            lines.append(f"{check:<{width}}  {expected:>9,}  {caught:>9,}  {expected - caught:>7,}")
        total, caught = sum(self.expected.values()), sum(self.caught.values())
        lines += [f"{'total':<{width}}  {total:>9,}  {caught:>9,}  {total - caught:>7,}", "",
                  f"false positives (rejected, but not in the answer key): {len(self.false_positives):,}"]
        lines += [f"  {fp}" for fp in self.false_positives[:10]]
        lines += [f"missed: {len(self.missed):,}"] + [f"  {m}" for m in self.missed[:10]]
        lines += ["", "processed rows per dataset (expected from the key / actual):"]
        lines += [f"  {name:<10} {e:>10,} / {a:>10,}  {'✓' if e == a else '✗'}" for name, (e, a) in self.counts.items()]
        lines += ["", "PASSED" if self.passed else "FAILED"]
        return "\n".join(lines)


def newest_file(root: Path, dataset: str) -> Path | None:
    batch = latest_batch_folder(root / dataset)
    if batch is None:
        return None
    files = [p for p in batch.iterdir() if p.suffix in (".csv", ".jsonl")]
    return files[0] if files else None


def latest_batch_folder(dataset_dir: Path) -> Path | None:
    """Processed and rejected partitions are batch_id=… straight under the dataset (no ingest_date level)."""
    batches = sorted(dataset_dir.glob("batch_id=*"))
    return batches[-1] if batches else latest_batch(dataset_dir)


def read_rows(path: Path) -> list[dict[str, Any]]:
    """A rejected file (CSV or JSON lines), or a processed build (Parquet, values as the text they came as)."""
    if path.is_dir():
        return storage.read_rows(path)
    with path.open(encoding="utf-8", newline="") as handle:
        if path.suffix == ".csv":
            return list(csv.DictReader(handle))
        return [json.loads(line) for line in handle if line.strip()]


def key_of(row: dict[str, Any], dataset: str) -> tuple[str, ...]:
    return tuple(str(row[k]) for k in KEYS[dataset])


def verify(answer_key: dict[str, Any], processed_dir: Path, reject_dir: Path) -> Report:
    report = Report()
    rejected: dict[tuple[str, int], str] = {}
    processed: dict[str, dict[tuple[str, ...], list[dict[str, Any]]]] = {}
    columns: dict[str, list[str]] = {}
    for dataset in KEYS:
        reject_file = newest_file(reject_dir, dataset)
        for row in read_rows(reject_file) if reject_file else []:
            rejected[(Path(row["source_file"]).name, int(row["source_row"]))] = row["rule_id"]
        processed_file = storage.current_build(processed_dir / dataset)
        by_key: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
        rows = read_rows(processed_file) if processed_file else []
        for row in rows:
            by_key[key_of(row, dataset)].append(row)
        processed[dataset] = by_key
        columns[dataset] = list(rows[0]) if rows else []

    def expect(check: str, ok: bool, where: str) -> None:
        report.expected[check] += 1
        if ok:
            report.caught[check] += 1
        else:
            report.missed.append(f"{check}: {where}")

    expected_rejects: set[tuple[str, int]] = set()
    removed: Counter[str] = Counter()  # dataset -> rows that should be gone as duplicates
    for item in answer_key["injections"]:
        file, row, noise = item["file"], item["row_index"], item["noise_type"]
        dataset = DATASET_OF[file]
        where = f"{file} row {row} {item.get('business_key')}"
        rule = {"invalid_status": STATUS_RULE.get(file), "bad_timestamp": "R07", "orphan_id": "R02"}.get(noise)
        if noise == "null_or_zero_amount" and (file == "payments.csv" or "also_blanked" in item):
            rule = "R09"
        if rule:
            expected_rejects.add((file, row))
            expect(f"rejected {rule} ({noise})", rejected.get((file, row)) == rule, where)
        elif noise == "encoding":
            # The generator put an accent in ("Pune" -> "Puné") and then damaged the bytes: the repair must give "Puné" back
            column, meant = item["column"], accented(item["original_value"])
            if column == "city":
                meant = standardize_city(meant) or ""
            copies = processed[dataset].get(tuple(str(item["business_key"][k]) for k in KEYS[dataset]), [])
            ok = len(copies) == 1 and str(copies[0].get("encoding_repaired")).lower() == "true" and copies[0].get(column) == meant
            expect("repaired ENC01 (encoding)", ok, where)
        elif noise == "null_or_zero_amount":
            key = (str(item["business_key"]["order_id"]), str(item["business_key"]["line_no"]))
            [kept] = processed["orders"].get(key, [{}])[:1] or [{}]
            ok = str(kept.get("amount_recalculated")).lower() == "true" and \
                abs(Decimal(kept.get("line_total") or "0") - Decimal(item["original_value"])) <= Decimal("0.01")
            expect("recalculated R09 (null_or_zero_amount)", ok, where)
        elif noise == "duplicate_row":
            removed[dataset] += 1
            copies = processed[dataset].get(tuple(str(item["business_key"][k]) for k in KEYS[dataset]), [])
            ok = len(copies) == 1 and (dataset == "events" or copies[0]["updated_at"] == item["dirty_value"])
            expect("deduplicated R08 (duplicate_row)", ok, where)
        elif noise == "late_event":
            copies = processed["events"].get((item["business_key"]["event_id"],), [])
            expect("kept (late_event)", len(copies) == 1 and copies[0].get("received_at") == item["dirty_value"], where)
        elif noise == "schema_drift":
            removed[dataset] += item["rows"]  # the same variants as inventory.csv: one copy of each is kept
            ok = "last_counted_by" not in columns["inventory"] and "warehouse_id" in columns["inventory"] and all(
                rows[0].get("warehouse_id") for rows in processed["inventory"].values())
            expect("mapped (schema_drift)", ok, file)

    report.false_positives = [f"{file} row {row}: {rule}" for (file, row), rule in sorted(rejected.items())
                              if (file, row) not in expected_rejects]
    rows_in: Counter[str] = Counter()
    for file, counts in answer_key["files"].items():
        rows_in[DATASET_OF[file]] += counts["output_rows"]
    rejects_by_dataset = Counter(DATASET_OF[file] for file, _ in expected_rejects)
    for dataset in KEYS:
        actual = sum(len(v) for v in processed[dataset].values())
        report.counts[dataset] = (rows_in[dataset] - rejects_by_dataset[dataset] - removed[dataset], actual)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reject-dir", type=Path, required=True)
    parser.add_argument("--answer-key", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=None, help="the processed/ folder (default: next to --reject-dir)")
    args = parser.parse_args(argv)
    processed = args.output_dir or args.reject_dir.parent / "processed"
    report = verify(json.loads(args.answer_key.read_text(encoding="utf-8")), processed, args.reject_dir)
    print(report.render())
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
