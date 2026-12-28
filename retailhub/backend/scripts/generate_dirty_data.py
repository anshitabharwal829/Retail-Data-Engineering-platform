"""Make a dirty copy of the exported source files, with an answer key (phase B1).

    docker compose exec backend python -m scripts.generate_dirty_data --dirty-rate 0.05 --seed 42
    # or on your machine, from retailhub/ (standard library only, no database):
    python3 backend/scripts/generate_dirty_data.py --input-dir data/exports --output-dir data/dirty

Reads the clean files written by scripts.export_data and writes the same six files to the output
folder with systematic defects added, plus inventory_legacy.csv (an older column layout) and
answer_key.json, which lists every defect so the cleaning tests (phase B5) can check they caught
all of them. The simulator's own realistic mess (email typos, city casing, duplicate people, ...)
is already in the clean files and is not listed here.

--dirty-rate is the share of rows changed in each file (about; 0.05 = 5%). Each defect type keeps
its share of that (see RATES). The same input, seed and rate always give the same output.
"""

import argparse
import csv
import io
import json
import os
import random
import shutil
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

DATA_DIR = Path(os.environ.get("DATA_DIR", "data"))
BASE_RATE = 0.05
# Share of a file's rows at --dirty-rate 0.05; all scale with dirty_rate / 0.05
RATES = {
    "duplicate_row": 0.02,
    "null_or_zero_amount": 0.01,
    "orphan_id": 0.01,
    "invalid_status": 0.01,
    "late_event": 0.02,
    "bad_timestamp": 0.005,
    "encoding": 0.01,
}
INVALID_STATUSES = ["PROCESSING", "PARTIAL", "UNKNOWN", ""]
TS = "%Y-%m-%dT%H:%M:%S.%fZ"
ORPHAN_OFFSET = 100_000  # orphan ids start this far above the largest real id
LEGACY_DROPPED = "warehouse_id"
LEGACY_ADDED = "last_counted_by"

Row = dict[str, Any]


def parse_ts(value: str) -> datetime:
    return datetime.strptime(value, TS)


def fmt_ts(value: datetime) -> str:
    return value.strftime(TS)


class Injector:
    """Chooses rows, and records every change in the answer key."""

    def __init__(self, seed: int, dirty_rate: float) -> None:
        self.seed = seed
        self.dirty_rate = dirty_rate
        self.scale = dirty_rate / BASE_RATE
        self.injections: list[Row] = []
        self.files: dict[str, Row] = {}

    def rng(self, name: str) -> random.Random:
        # One generator per file: changing one file's rules never shifts another file's choices
        return random.Random(f"{self.seed}:{name}")

    def count(self, rows: int, noise: str) -> int:
        return round(rows * RATES[noise] * self.scale)

    def pick(self, rng: random.Random, rows: int, noises: list[str]) -> dict[int, str]:
        """Row index -> defect. Each row gets at most one, so every entry in the key is exact."""
        counts = [(noise, self.count(rows, noise)) for noise in noises]
        chosen = rng.sample(range(rows), min(rows, sum(k for _, k in counts)))
        plan: dict[int, str] = {}
        start = 0
        for noise, k in counts:
            plan.update(dict.fromkeys(chosen[start:start + k], noise))
            start += k
        return plan

    def record(self, file: str, row_index: int | None, noise_type: str, column: str | None,
               original: Any, dirty: Any, key: Row | None, **extra: Any) -> None:
        self.injections.append({
            "file": file, "row_index": row_index, "noise_type": noise_type, "column": column,
            "original_value": original, "dirty_value": dirty, "business_key": key, **extra,
        })

    def answer_key(self) -> Row:
        by_type = Counter(i["noise_type"] for i in self.injections)
        by_file = Counter(i["file"] for i in self.injections)
        return {
            "run_seed": self.seed,
            "dirty_rate": self.dirty_rate,
            "row_index": "0-based data row in the dirty file (CSV header not counted; JSON array index; JSONL line)",
            "files": self.files,
            "injections": self.injections,
            "summary": {
                "total_rows_affected": len(self.injections),
                "by_type": dict(sorted(by_type.items())),
                "by_file": dict(sorted(by_file.items())),
            },
        }


def bad_timestamp(rng: random.Random) -> str:
    kind = rng.choice(["epoch_zero", "year_1970", "year_2099"])
    if kind == "epoch_zero":
        return "1970-01-01T00:00:00.000000Z"
    year = 1970 if kind == "year_1970" else 2099
    return fmt_ts(datetime(year, 1, 1) + timedelta(seconds=rng.randrange(365 * 86400)))


def accented(text: str) -> str:
    """'Pune' -> 'Puné': a character outside ASCII, so a wrong decoding shows."""
    # Only letters whose UTF-8 bytes all exist in Windows-1252, so the mojibake stays printable
    for plain, accent in (("e", "é"), ("u", "ü"), ("a", "á"), ("o", "ö"), ("i", "ï"),
                          ("E", "É"), ("U", "Ü"), ("O", "Ö")):
        if plain in text:
            return text.replace(plain, accent, 1)
    return text + "é"


def mojibake(text: str) -> str:
    """UTF-8 bytes read back as Windows-1252: 'Puné' -> 'PunÃ©'."""
    return accented(text).encode("utf-8").decode("cp1252")


# --- CSV helpers -------------------------------------------------------------------------------


def read_csv(path: Path) -> tuple[list[str], list[Row]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def write_csv(path: Path, columns: list[str], rows: list[Row]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


Planned = list[tuple[Row, Row | None]]  # (row, change to record, or None)


def flush(inj: Injector, file: str, path: Path, columns: list[str], planned: Planned,
          key_of: Any, input_rows: int) -> None:
    write_csv(path, columns, [row for row, _ in planned])
    for index, (row, change) in enumerate(planned):
        if change:
            if "duplicate_of" in change:  # point at the row index of the original, now known
                change["duplicate_of_row"] = index - 1
                del change["duplicate_of"]
            inj.record(file, index, key=key_of(row), **change)
    inj.files[file] = {"input_rows": input_rows, "output_rows": len(planned)}


def shifted(value: str, rng: random.Random, low: float, high: float) -> str:
    return fmt_ts(parse_ts(value) + timedelta(seconds=rng.uniform(low, high)))


# --- one function per file ---------------------------------------------------------------------


def dirty_orders(inj: Injector, src: Path, dst: Path, max_customer: int, max_product: int) -> None:
    columns, rows = read_csv(src / "orders.csv")
    rng = inj.rng("orders")
    plan = inj.pick(rng, len(rows), ["duplicate_row", "null_or_zero_amount", "invalid_status", "bad_timestamp"])
    orphans_after = Counter(rng.choices(range(len(rows)), k=inj.count(len(rows), "orphan_id")))
    next_order = max(int(r["order_id"]) for r in rows) + ORPHAN_OFFSET

    planned: Planned = []
    for i, original in enumerate(rows):
        row = dict(original)
        noise = plan.get(i)
        change: Row | None = None
        if noise == "null_or_zero_amount":
            dirty = rng.choice([None, "0.00"])
            change = {"noise_type": noise, "column": "line_total", "original": row["line_total"], "dirty": dirty}
            row["line_total"] = "" if dirty is None else dirty
            if rng.random() < 0.25:  # price lost too: the amount cannot be worked out again
                change["also_blanked"] = {"unit_price": row["unit_price"]}
                row["unit_price"] = ""
                change["expected_handling"] = "reject: MISSING_AMOUNT (R09)"
            else:
                change["expected_handling"] = "recalculate quantity × (unit_price − discount_per_unit), amount_recalculated = true (R09)"
        elif noise == "invalid_status":
            dirty = rng.choice(INVALID_STATUSES)
            change = {"noise_type": noise, "column": "order_status", "original": row["order_status"], "dirty": dirty,
                      "expected_handling": "reject: INVALID_STATUS (R05)"}
            row["order_status"] = dirty
        elif noise == "bad_timestamp":
            dirty = bad_timestamp(rng)
            change = {"noise_type": noise, "column": "order_timestamp", "original": row["order_timestamp"], "dirty": dirty,
                      "expected_handling": "reject: BAD_TIMESTAMP (R07)"}
            row["order_timestamp"] = dirty
        planned.append((row, change))

        if noise == "duplicate_row":
            copy = dict(row)
            copy["updated_at"] = shifted(row["updated_at"], rng, 1, 3600)
            planned.append((copy, {"noise_type": noise, "column": "updated_at", "original": row["updated_at"],
                                   "dirty": copy["updated_at"], "duplicate_of": True,
                                   "expected_handling": "deduplicate on order_id + line_no, keep the later updated_at (R08)"}))

        for _ in range(orphans_after[i]):
            next_order += 1
            orphan = dict(row, order_id=str(next_order), line_no="1", order_number=f"RH-LEGACY-{next_order}")
            if rng.random() < 0.5:
                column, value = "customer_id", str(max_customer + ORPHAN_OFFSET + rng.randrange(1000))
            else:
                column, value = "product_id", str(max_product + ORPHAN_OFFSET + rng.randrange(1000))
            orphan[column] = value
            planned.append((orphan, {"noise_type": "orphan_id", "column": column, "original": None, "dirty": value,
                                     "inserted": True, "expected_handling": "reject: ORPHAN_ID (R02)"}))

    flush(inj, "orders.csv", dst / "orders.csv", columns, planned,
          lambda r: {"order_id": int(r["order_id"]), "line_no": int(r["line_no"])}, len(rows))


def dirty_payments(inj: Injector, src: Path, dst: Path) -> None:
    columns, rows = read_csv(src / "payments.csv")
    rng = inj.rng("payments")
    plan = inj.pick(rng, len(rows), ["duplicate_row", "null_or_zero_amount", "invalid_status"])
    orphans_after = Counter(rng.choices(range(len(rows)), k=inj.count(len(rows), "orphan_id")))
    # Above the orphan orders in orders.csv as well, so these match no order in either file
    next_order = max(int(r["order_id"]) for r in rows) + 2 * ORPHAN_OFFSET

    planned: Planned = []
    for i, original in enumerate(rows):
        row = dict(original)
        noise = plan.get(i)
        change: Row | None = None
        if noise == "null_or_zero_amount":
            dirty = rng.choice([None, "0.00"])
            change = {"noise_type": noise, "column": "amount", "original": row["amount"], "dirty": dirty,
                      "expected_handling": "reject: MISSING_AMOUNT (R09), or take the order total from orders"}
            row["amount"] = "" if dirty is None else dirty
        elif noise == "invalid_status":
            dirty = rng.choice(INVALID_STATUSES)
            change = {"noise_type": noise, "column": "payment_status", "original": row["payment_status"], "dirty": dirty,
                      "expected_handling": "reject: INVALID_STATUS (R06)"}
            row["payment_status"] = dirty
        planned.append((row, change))

        if noise == "duplicate_row":
            copy = dict(row)
            copy["updated_at"] = shifted(row["updated_at"], rng, 1, 3600)
            planned.append((copy, {"noise_type": noise, "column": "updated_at", "original": row["updated_at"],
                                   "dirty": copy["updated_at"], "duplicate_of": True,
                                   "expected_handling": "deduplicate on payment_id, keep the later updated_at (R08)"}))

        for _ in range(orphans_after[i]):
            next_order += 1
            orphan = dict(row, payment_id=f"PAY-{next_order:07d}", order_id=str(next_order), order_number=f"RH-LEGACY-{next_order}")
            planned.append((orphan, {"noise_type": "orphan_id", "column": "order_id", "original": None, "dirty": next_order,
                                     "inserted": True, "expected_handling": "reject: ORPHAN_ID (R02)"}))

    flush(inj, "payments.csv", dst / "payments.csv", columns, planned, lambda r: {"payment_id": r["payment_id"]}, len(rows))


def dirty_customers(inj: Injector, src: Path, dst: Path) -> None:
    """City names with encoding damage. Half are mojibake (valid UTF-8, wrong letters); half are
    raw Latin-1 bytes, which are not UTF-8 at all, so a strict reader fails on them."""
    columns, rows = read_csv(src / "customers.csv")
    rng = inj.rng("customers")
    with_city = [i for i, r in enumerate(rows) if r["city"]]
    chosen = sorted(rng.sample(with_city, min(len(with_city), inj.count(len(rows), "encoding"))))
    latin1 = set(chosen[::2])
    sentinel = "\x00CITY\x00"

    with (dst / "customers.csv").open("wb") as handle:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        handle.write(buffer.getvalue().encode("utf-8"))
        for i, row in enumerate(rows):
            buffer.seek(0)
            buffer.truncate()
            out = dict(row)
            raw: bytes | None = None
            if i in latin1:
                raw = accented(row["city"]).encode("latin-1")
                out["city"] = sentinel
            elif i in chosen:
                out["city"] = mojibake(row["city"])
            writer.writerow(out)
            line = buffer.getvalue().encode("utf-8")
            if raw is not None:
                line = line.replace(sentinel.encode("utf-8"), raw)
            handle.write(line)

            if i in chosen:
                kind = "latin1_bytes" if raw is not None else "mojibake"
                dirty = raw.decode("latin-1").encode("unicode_escape").decode("ascii") if raw is not None else out["city"]
                inj.record("customers.csv", i, "encoding", "city", row["city"], dirty,
                           {"customer_id": int(row["customer_id"])}, encoding_issue=kind,
                           expected_handling="repair or flag the city, then standardise it (R10)")
    inj.files["customers.csv"] = {"input_rows": len(rows), "output_rows": len(rows)}


def dirty_products(inj: Injector, src: Path, dst: Path) -> None:
    with (src / "products.json").open(encoding="utf-8") as handle:
        products = json.load(handle)
    rng = inj.rng("products")
    chosen = rng.sample(range(len(products)), min(len(products), inj.count(len(products), "encoding")))
    for i in sorted(chosen):
        original = products[i]["product_name"]
        products[i]["product_name"] = mojibake(original)
        inj.record("products.json", i, "encoding", "product_name", original, products[i]["product_name"],
                   {"product_id": products[i]["product_id"]}, encoding_issue="mojibake",
                   expected_handling="repair (decode as cp1252, re-read as UTF-8) or flag")
    with (dst / "products.json").open("w", encoding="utf-8") as handle:
        json.dump(products, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    inj.files["products.json"] = {"input_rows": len(products), "output_rows": len(products)}


def dirty_inventory(inj: Injector, src: Path, dst: Path) -> None:
    """inventory.csv is copied unchanged; inventory_legacy.csv is the same data in an older layout."""
    shutil.copyfile(src / "inventory.csv", dst / "inventory.csv")
    columns, rows = read_csv(src / "inventory.csv")
    legacy_columns = [c for c in columns if c != LEGACY_DROPPED] + [LEGACY_ADDED]
    rng = inj.rng("inventory")
    counters = ["store-ops", "night-shift", "audit-team"]
    legacy = [{**{c: r[c] for c in columns if c != LEGACY_DROPPED}, LEGACY_ADDED: rng.choice(counters)} for r in rows]
    write_csv(dst / "inventory_legacy.csv", legacy_columns, legacy)
    inj.record("inventory_legacy.csv", None, "schema_drift", None, None, None, None,
               missing_columns=[LEGACY_DROPPED], extra_columns=[LEGACY_ADDED], rows=len(rows),
               expected_handling="map to the current layout: warehouse_id defaults to WH-001, drop last_counted_by")
    inj.files["inventory.csv"] = {"input_rows": len(rows), "output_rows": len(rows)}
    inj.files["inventory_legacy.csv"] = {"input_rows": len(rows), "output_rows": len(rows)}


def read_lines(path: Path) -> Iterator[str]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield line


def dirty_events(inj: Injector, src: Path, dst: Path) -> None:
    """Streams the file: events.jsonl is large. Every event gets received_at (when the pipeline
    got it), a few seconds after event_timestamp. Late events keep their real event_timestamp but
    arrive 1-7 days later, at the end of the file, in arrival order."""
    path = src / "events.jsonl"
    total = sum(1 for _ in read_lines(path))
    rng = inj.rng("events")
    plan = inj.pick(rng, total, ["duplicate_row", "late_event", "bad_timestamp"])
    late: list[Row] = []
    index = 0

    def key(event: Row) -> Row:
        return {"event_id": event["event_id"]}

    with (dst / "events.jsonl").open("w", encoding="utf-8") as out:
        def emit(event: Row) -> int:
            nonlocal index
            out.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
            index += 1
            return index - 1

        for i, line in enumerate(read_lines(path)):
            event = json.loads(line)
            happened = parse_ts(event["event_timestamp"])
            noise = plan.get(i)
            if noise == "late_event":
                event["received_at"] = fmt_ts(happened + timedelta(seconds=rng.uniform(86400, 7 * 86400)))
                late.append(event)
                continue
            event["received_at"] = fmt_ts(happened + timedelta(seconds=rng.uniform(0.05, 3)))
            if noise == "bad_timestamp":
                dirty = bad_timestamp(rng)
                original, event["event_timestamp"] = event["event_timestamp"], dirty
                inj.record("events.jsonl", emit(event), noise, "event_timestamp", original, dirty, key(event),
                           expected_handling="reject: BAD_TIMESTAMP (R07); received_at is still right")
                continue
            first = emit(event)
            if noise == "duplicate_row":
                copy = dict(event)
                copy["event_timestamp"] = fmt_ts(happened + timedelta(milliseconds=rng.randint(1, 500)))
                copy["received_at"] = shifted(event["received_at"], rng, 1, 30)
                inj.record("events.jsonl", emit(copy), noise, "event_timestamp", event["event_timestamp"],
                           copy["event_timestamp"], key(copy), duplicate_of_row=first,
                           expected_handling="deduplicate on event_id, keep one (R08)")

        for event in sorted(late, key=lambda e: e["received_at"]):
            inj.record("events.jsonl", emit(event), "late_event", "received_at", event["event_timestamp"],
                       event["received_at"], key(event),
                       expected_handling="accept; load into the partition of event_timestamp, not of received_at")

    inj.files["events.jsonl"] = {"input_rows": total, "output_rows": index}


def generate(input_dir: Path, output_dir: Path, dirty_rate: float, seed: int) -> Row:
    if not 0 <= dirty_rate <= 0.5:
        raise ValueError("--dirty-rate must be between 0 and 0.5")
    output_dir.mkdir(parents=True, exist_ok=True)
    inj = Injector(seed, dirty_rate)

    _, customers = read_csv(input_dir / "customers.csv")
    with (input_dir / "products.json").open(encoding="utf-8") as handle:
        products = json.load(handle)
    max_customer = max((int(c["customer_id"]) for c in customers), default=0)
    max_product = max((int(p["product_id"]) for p in products), default=0)

    dirty_customers(inj, input_dir, output_dir)
    dirty_products(inj, input_dir, output_dir)
    dirty_orders(inj, input_dir, output_dir, max_customer, max_product)
    dirty_payments(inj, input_dir, output_dir)
    dirty_inventory(inj, input_dir, output_dir)
    dirty_events(inj, input_dir, output_dir)

    key = inj.answer_key()
    with (output_dir / "answer_key.json").open("w", encoding="utf-8") as handle:
        json.dump(key, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    return key


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input-dir", type=Path, default=DATA_DIR / "exports")
    parser.add_argument("--output-dir", type=Path, default=DATA_DIR / "dirty")
    parser.add_argument("--dirty-rate", type=float, default=0.05)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    key = generate(args.input_dir, args.output_dir, args.dirty_rate, args.seed)
    summary = key["summary"]
    print(f"Wrote dirty files to {args.output_dir} (seed {args.seed}, dirty rate {args.dirty_rate})")
    for file, counts in key["files"].items():
        print(f"  {file:<22} {counts['input_rows']:>10,} rows in, {counts['output_rows']:>10,} out, "
              f"{summary['by_file'].get(file, 0):>7,} changed")
    print("Defects by type:")
    for noise, count in summary["by_type"].items():
        print(f"  {noise:<22} {count:>7,}")
    print(f"  {'total':<22} {summary['total_rows_affected']:>7,}")
    print(f"Answer key: {args.output_dir / 'answer_key.json'}")


if __name__ == "__main__":
    main()
