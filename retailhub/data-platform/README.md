# RetailHub data platform

Part B of the project: a data pipeline built on the shop's data. Plain Python for extraction,
PySpark (3.5, local mode, Java 17 in the image) for cleaning, joins and aggregates, Parquet for
storage and DuckDB for SQL over it; DuckDB and object storage come in
later phases. Everything runs locally and is free.

| Phase | What | Status |
| --- | --- | --- |
| B1 | Source files, dirty test data, data dictionary (`backend/scripts/`, `docs/data-dictionary.md`) | done |
| B2 | Source extractors (`pipeline/ingestion/`) | done |
| B3 | The data lake: raw, processed, analytics and rejected layers (`data/lake/`, `pipeline/common/lake.py`) | done |
| B4 | The schema catalog and validation (`pipeline/catalog/`) | done |
| B5 | PySpark cleaning jobs: raw → processed and rejected (`pipeline/cleaning/`) | done |
| B6 | Joins and the star schema: processed → analytics (`pipeline/transformation/`) | done |
| B7 | Sales, payment and inventory aggregates, revenue rule R14 (`pipeline/aggregation/`) | done |
| B8 | Parquet everywhere after raw, monthly partitions, format benchmark, DuckDB queries (`pipeline/common/storage.py`, `pipeline/query/`, `pipeline/benchmarks/`, `sql/`) | done |

The design, the layers and the rules every job follows are in [`docs/architecture.md`](../docs/architecture.md).

## Running it

The pipeline has its own container. `docker compose up` does not start it; each job is a
`docker compose run`. Files are in `retailhub/data/` on your machine (`/data` in the container).

```bash
# Once, on an existing database: the read-only user (new databases get it automatically)
docker compose exec mysql bash /docker-entrypoint-initdb.d/02-pipeline-reader.sh

# Create the lake's folders (every extractor also does this when it writes to the lake)
docker compose run --rm pipeline python -m pipeline.common.lake

# Land the exported files (B1) unchanged in data/lake/raw/
docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion
docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion --dataset customers --show-types
# The dirty files go to the scratch lake data/test-lake/: raw/ is never deleted, so test data must not land there
docker compose run --rm pipeline sh -c "python -m pipeline.ingestion.file_ingestion --source-dir /data/dirty --output-dir /data/test-lake/raw \
    && python -m pipeline.catalog.validate --data-dir /data/test-lake/raw"

# Extract straight from MySQL
docker compose run --rm pipeline python -m pipeline.ingestion.mysql_extractor                # full load
docker compose run --rm pipeline python -m pipeline.ingestion.mysql_extractor --incremental  # only changes

# Optional: the catalogue through the shop's API
docker compose run --rm pipeline python -m pipeline.ingestion.api_extractor

# Check the newest raw batch of every dataset against the catalog
docker compose run --rm pipeline python -m pipeline.catalog.validate
docker compose run --rm pipeline python -m pipeline.catalog.validate --dataset orders --verbose

# Clean raw → processed/ and rejected/ (all six datasets, or one)
docker compose run --rm pipeline python -m pipeline.cleaning
docker compose run --rm pipeline python -m pipeline.cleaning --dataset orders

# The dirty files, end to end in the scratch lake data/test-lake/, checked against the answer key
docker compose run --rm pipeline sh -c "python -m pipeline.ingestion.file_ingestion --source-dir /data/dirty --output-dir /data/test-lake/raw \
    && python -m pipeline.cleaning --input-dir /data/test-lake/raw --output-dir /data/test-lake/processed --reject-dir /data/test-lake/rejected \
    && python -m pipeline.cleaning.verify_against_answer_key --reject-dir /data/test-lake/rejected --answer-key /data/dirty/answer_key.json"

# Join processed → analytics: enriched orders, payment summary, star schema (B6)
docker compose run --rm pipeline python -m pipeline.transformation
docker compose run --rm pipeline python -m pipeline.transformation --input-dir /data/lake/processed --output-dir /data/lake/analytics

# Aggregate → analytics: sales, payments, inventory (B7), or one of them
docker compose run --rm pipeline python -m pipeline.aggregation
docker compose run --rm pipeline python -m pipeline.aggregation --job sales --input-dir /data/lake/analytics --output-dir /data/lake/analytics

# Everything after ingestion: clean → join → aggregate, quality checks after each (B10);
# stops at the first stage that fails; exit code 1 if the run failed
docker compose run --rm pipeline python -m pipeline --all
docker compose run --rm pipeline python -m pipeline --all --raw-dir /data/test-lake/raw --lake-dir /data/test-lake
# Start at a later stage, on the lake as it is: transformation, aggregation, or quality (only the checks)
docker compose run --rm pipeline python -m pipeline --from transformation
docker compose run --rm pipeline python -m pipeline --from quality

# Incremental (B11): only what changed since each dataset's watermark (data/lake/state/watermarks.json)
docker compose run --rm pipeline python -m pipeline --all --mode incremental
docker compose run --rm pipeline python -m pipeline --all --mode auto                    # full the first time, then incremental
docker compose run --rm pipeline python -m pipeline --all --mode auto --source mysql     # land from MySQL first, then process
docker compose run --rm pipeline python -m pipeline --reset-watermarks                   # the next run is a full load
docker compose run --rm pipeline python -m pipeline.ingestion --mode incremental --source files   # only land (never moves watermarks)
# A simulated day of changes (5 customers move, 3 prices up 10%, 10 new orders, 2 new customers) as incremental raw batches
docker compose run --rm pipeline python -m pipeline.incremental.simulate_changes --lake-dir /data/lake --seed 42

# SQL over the lake with DuckDB (B8): an interactive shell, a .sql file, or one statement
docker compose run --rm pipeline python -m pipeline.query
docker compose run --rm -T pipeline python -m pipeline.query --file sql/revenue_analysis.sql
docker compose run --rm -T pipeline python -m pipeline.query --sql "SELECT sale_date, total_revenue
    FROM read_parquet('data/lake/analytics/daily-sales/**/*.parquet') ORDER BY sale_date LIMIT 10"
docker compose run --rm -T pipeline python -m pipeline.query --lake-dir /data/test-lake --file sql/payment_analysis.sql

# The seven business questions' answers (B9) → docs/sample-results/*.md
docker compose run --rm -T -v ./docs:/docs pipeline python -m pipeline.query.sample_results --output-dir /docs/sample-results

# Compare CSV, JSON, Parquet (Snappy, Gzip, Zstd), ORC and Avro, and measure partition pruning (B8);
# --update-doc writes the tables into docs/performance.md
docker compose run --rm -T -v ./docs:/docs pipeline python -m pipeline.benchmarks.format_comparison --update-doc /docs/performance.md

# Tests, lint, types
docker compose run --rm pipeline pytest
docker compose run --rm pipeline sh -c "ruff check . && mypy"
```

Settings come from environment variables (docker-compose passes `.env`): `PIPELINE_DB_USER`,
`PIPELINE_DB_PASSWORD`, `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `DATA_DIR` (and optionally
`SOURCE_DIR`, `RAW_DIR`, `LOGS_DIR`, `WATERMARK_FILE`, `CATALOG_FILE`, `API_BASE_URL`). There are no
credentials in the code.

Spark settings can be changed with `SPARK_DRIVER_MEMORY` (default `2g`), `SPARK_SHUFFLE_PARTITIONS` (`8`),
`SPARK_MASTER` (`local[*]`) and `SPARK_LOG_LEVEL` (`ERROR`).

## Layout

```
pipeline/
├── catalog/
│   ├── schemas.yaml       the catalog: columns, types, keys, allowed values, locations
│   ├── catalog.py         get_schema(), get_location(), and the checks run when it loads
│   └── validate.py        newest raw batch of each dataset against the catalog
├── cleaning/
│   ├── base_cleaner.py    read, rules, dedupe (R08), write, reconcile, publish: shared by all six
│   ├── clean_*.py         one job per dataset: its rules in order, and its fixes
│   ├── __main__.py        python -m pipeline.cleaning
│   └── verify_against_answer_key.py   cleaning output vs the dirty generator's answer key
├── transformation/
│   ├── join_retail_data.py  enriched-orders (LEFT JOINs) and order-payment-summary
│   ├── star_schema.py     fact_sales, dim_customer, dim_product, dim_date, and their checks
│   └── __main__.py        python -m pipeline.transformation
├── aggregation/           (README.md: the jobs, R14, the reconciliation)
│   ├── sales_aggregation.py   daily, monthly, product, customer sales; revenue reconciliation
│   ├── payment_analysis.py    per day and method; per method
│   ├── inventory_analysis.py  stock levels, low-stock alerts
│   └── __main__.py        python -m pipeline.aggregation [--job sales|payments|inventory]
├── query/
│   ├── duckdb_engine.py   DuckDBEngine: views over the lake's Parquet, query(), query_df(), profile()
│   ├── sample_results.py  the `-- Sample:` queries in sql/ → docs/sample-results/*.md (B9)
│   └── __main__.py        python -m pipeline.query: shell, --file, --sql
├── quality/
│   └── data_quality.py    DataQualityCheck, CheckResult: 18 checks after cleaning, joins, aggregates (B10)
├── benchmarks/
│   └── format_comparison.py  formats, codecs and partition pruning, measured (docs/performance.md)
├── runner.py              the run: stages, checks, retry, audit record, summary (B10); modes and watermarks (B11)
├── __main__.py            python -m pipeline --all | --from <stage> | --reset-watermarks [--mode] [--source]
├── incremental/
│   ├── watermark.py       WatermarkStore: <lake>/state/watermarks.json, saved only when a run succeeds (B11)
│   └── simulate_changes.py  a day of changes in the shop, as incremental raw batches (B11)
├── common/
│   ├── spark.py           the local SparkSession
│   ├── storage.py         Parquet layout: partitions, stage → count back → commit, read_rows()
│   ├── gold.py            read processed/analytics builds; write Gold, verify the count, publish
│   ├── revenue.py         R14: apply_revenue_filter()
│   ├── cleaning_rules.py  R07, R09, R10, ENC01 as Python and as Spark expressions
│   ├── reconciliation.py  input = valid + rejected + duplicates, or fail
│   ├── config.py          settings from the environment
│   ├── lake.py            the layers, the lake rules, ensure_lake(), latest_batch()
│   ├── logging_utils.py   StructuredLogger: JSON log lines with run_id; log files and runs.jsonl
│   ├── retry.py           backoff 1 s, 2 s, 4 s on transient errors only
│   ├── schemas.py         does a value fit a type; per-column profiles
│   ├── profiling.py       read a file once and compare it with its catalog entry
│   ├── landing.py         batch paths, manifests, checksums
│   └── report.py          the summary table
├── ingestion/
│   ├── __main__.py        python -m pipeline.ingestion --mode full|incremental|auto --source files|mysql (B11)
│   ├── file_ingestion.py  exported files → lake/raw
│   ├── mysql_extractor.py MySQL → lake/raw, full or incremental
│   └── api_extractor.py   catalogue API → lake/raw (optional path)
└── tests/
```

## The raw layer

```
data/lake/raw/<dataset>/ingest_date=2026-12-28/batch_id=20261228T064426Z-ec029fe1/
    orders.csv          the data, exactly as it arrived
    _manifest.json      source, mode, rows, bytes, SHA-256, schema findings, watermark range, run_id
data/watermarks.json    where each dataset's incremental extract stopped
data/logs/<job>/<date>.jsonl   every log line of every run
data/logs/runs.jsonl           one line per run: run_id, job, status, rows, paths, duration
```

- **`ingest_date`** is the day it was landed (UTC). It is not the day the data is about: that is
  for the cleaning and partitioning phases to work out from the rows themselves.
- **`batch_id`** keeps every run. An incremental after a full load, or the dirty files after the
  clean ones, land beside the earlier run and never replace it. One run uses one `batch_id`
  across all datasets, so a run's files are easy to find together.
- **The manifest** says what is in the batch and whether it was checked, without opening the
  data. Later phases read it to decide what to process.

## The processed and rejected layers

```
data/lake/processed/<dataset>/batch_id=<newest raw batch read>/part-….snappy.parquet  typed, cleaned, + run_id
data/lake/processed/events/event_year=YYYY/event_month=M/part-….snappy.parquet       the large one, by IST month
data/lake/rejected/<dataset>/batch_id=<the same>/<dataset>.csv|.jsonl                 raw values + rule_id, reject_code,
                                                                                      reject_reason, source_file,
                                                                                      source_row, run_id, rejected_at
each with a _manifest.json: inputs, reconciliation, counts per rule, amounts recalculated
```

processed/ holds the current build of each dataset: a new one replaces it (raw keeps every batch,
so any build can be made again). rejected/ keeps one partition per input batch, as the CSV or JSON
lines the rows came in, so a person can read the raw values.

Each job prints its reconciliation, and fails without publishing anything if
`input ≠ valid + rejected + duplicates`. Rerunning on the same raw batch replaces the partition;
the rules, their order and the reasons are in [`docs/data-dictionary.md`](../docs/data-dictionary.md#business-rules)
and the design in [`docs/architecture.md`](../docs/architecture.md#cleaning-raw-to-processed-and-rejected-phase-b5).

## The analytics layer

```
data/lake/analytics/enriched-orders/order_year=YYYY/order_month=M/part-….snappy.parquet + _manifest.json (at the top)
data/lake/analytics/star-schema/fact_sales/order_year=YYYY/order_month=M/…
data/lake/analytics/{daily-sales,payment-analysis}/year=YYYY/month=M/…
data/lake/analytics/monthly-sales/sale_year=YYYY/…
data/lake/analytics/order-payment-summary/batch_id=<processed batch>/part-….snappy.parquet + _manifest.json
data/lake/analytics/star-schema/{dim_customer,dim_product,dim_date}/batch_id=…/…
data/lake/analytics/{product-performance,customer-analysis,payment-method-summary,inventory-status,low-stock-alerts}/batch_id=…/…
```

The partitioned datasets carry `batch_id` in their rows and manifest instead of a folder. Why these
and not others, and what the partitions buy, is in
[`docs/performance.md`](../docs/performance.md#partitioning-and-partition-pruning).

Every job prints a summary (rows out, rows in) and its checks, and publishes an output only after
counting its rows back from the Parquet files. On the current data: 20,562 order lines, 0 orphans,
revenue (R14) ₹21,256,110.52, equal in all four sales tables and in a direct SQL sum. The
columns are in [`docs/data-dictionary.md`](../docs/data-dictionary.md#gold-datasets-datalakeanalytics-phases-b6-and-b7);
the star schema, the grain and why the aggregates are precomputed in
[`docs/architecture.md`](../docs/architecture.md#joins-and-the-star-schema-processed-to-analytics-phase-b6).

## SQL analysis (B9)

`sql/` has five files, 26 queries in all, answering seven business questions: revenue by
day, month and city (1), top products and categories (2), most frequent customers (3), payment
failure rates (4), cancelled and returned orders (5, `cancelled_returned_analysis.sql`), low
inventory (6) and month-over-month growth (7). Each file starts with the revenue rule (R14), and
each query's comment names its question and says `-- Applies R14` or `-- Does NOT apply R14`.

The answers on the current data are in [`docs/sample-results/`](../docs/sample-results/), one
markdown file per question, with the date and the batch they came from (emails, if any, shown as
`***@example.com`). `tests/test_queries.py` checks every question on a seven-order lake whose
answers were worked out by hand, including that revenue from order lines equals monthly-sales to
the paisa and that revenue + cancelled + returned = every order line.

## Monitoring (B10)

A run of `python -m pipeline` has one `run_id` (`20261228-104959-e0c16514`), and writes:

```
data/lake/logs/<run_id>.jsonl   every job's JSON log lines (with tracebacks, which the console leaves out)
data/lake/logs/audit.jsonl      one record per run: times, status, error, rows per stage, every check
data/lake/logs/latest_run.json  the last run's record
```

After each stage the quality checks run (`pipeline/quality/data_quality.py`); a failed `error`
check stops the run, a `warning` is printed and the run goes on:

```
Quality checks (aggregation):
  ✓ aggregation    daily_revenue_sums_to_monthly          every month equals the sum of its days, to the paisa
  ✓ aggregation    monthly_revenue_sums_to_total          months ₹21,256,110.52, enriched orders (R14) ₹21,256,110.52
  ✓ aggregation    no_negative_revenue                    no negative revenue in any aggregate
  ✓ aggregation    payment_success_rate_between_0_and_1   every success rate is between 0 and 1
  ✓ aggregation    daily_sales_has_no_gaps                a row for every day from 2026-09-23 to 2026-12-22
```

and the run ends with its summary:

```
═══════════════════════════════════════════════════════════════
  Pipeline Run Complete — 20261228-104959-e0c16514
═══════════════════════════════════════════════════════════════
  Duration:    104 seconds
  Status:      SUCCESS

  Cleaning:    6 datasets, 0 rejected, 0 duplicates
  Joins:       20,562 enriched orders, 0 orphans
  Aggregation: ₹21,256,110.52 total revenue
  Quality:     18/18 checks passed

  Logs:  /data/lake/logs/20261228-104959-e0c16514.jsonl
  Audit: /data/lake/logs/audit.jsonl
═══════════════════════════════════════════════════════════════
```

A job that fails with a transient error (Spark out of memory, an I/O error) is tried once more
after 5 seconds. The checks, the retry, the audit record and `--from` are explained in
[`docs/architecture.md`](../docs/architecture.md#monitoring-and-reliability-phase-b10).

## Incremental runs (B11)

The first run (or `--mode auto` on a new lake) is a full load and saves a watermark per dataset:
the newest `updated_at` processed and the newest raw batch read. After that, `--mode incremental`
reads only the raw batches landed since, and of them only the rows changed after the watermark;
cleans them with the same rules; and merges them into processed/ by business key (the latest
`updated_at` wins). Joins and aggregates are then rebuilt from the whole of processed/, so a
change reaches every report. The watermarks move only when the whole run succeeds; after a
failure, the next run reads the same records again, and the merge makes that harmless.

On the current data, after `simulate_changes --seed 42`:

```
  incremental: 7 read, 2 new, 5 updated, 514 unchanged → 521 rows     (customers)
  incremental: 3 read, 0 new, 3 updated, 207 unchanged → 210 rows     (products)
  incremental: 10 read, 10 new, 0 updated, 20,562 unchanged → 20,572 rows   (orders)
```

A second incremental run reads 0 rows and produces the same output. Export files are overwritten
by each export, so file ingestion re-lands a changed file whole (there is no "new rows only" in an
overwritten CSV); cleaning still reads only its changed rows. Deletes are not seen (polling CDC).
The design, its limits and log-based CDC are in
[`docs/architecture.md`](../docs/architecture.md#incremental-loading-and-cdc-phase-b11).

## The dashboard (B12)

The admin site reads the Gold layer with DuckDB: log in as admin and open **Data platform**
(`/admin/data-platform`: revenue, products, customers, payments, stock alerts, the last run) and
**Pipeline** (`/admin/pipeline`: the last 10 runs, their stages, rejects by rule). It shows the lake
as of the last run; run the pipeline and the pages update within 5 minutes (the API's cache).

## Troubleshooting

| You see | It means | Do |
| --- | --- | --- |
| `Pipeline Run FAILED`, `Error: <stage> failed in job <job> on dataset <dataset>: …` | that job failed; later stages did not run, earlier outputs are kept | fix the cause, then `python -m pipeline --from <stage>` (the summary prints the command) |
| `GoldError: cannot read <dataset> in …: No magic bytes found` | a Parquet file in that build is damaged | rerun the stage that writes it (`--from cleaning` for processed/), or restore the file |
| `GoldError: no <dataset> in …` | an earlier stage never published it | run from that stage, or run `--all` |
| `quality failed in job data_quality: N error-severity check(s) failed: <names> (…)` | the data broke a rule after it was published | look up the check's `details` in `audit.jsonl` / `latest_run.json` |
| `!` before a check, run still `SUCCESS` | a warning: worth a look, but it did not stop the run (`✗` is a failed error check) | e.g. `daily_sales_has_no_gaps` lists the missing days |
| `transient error, retrying in 5 s` | Spark ran out of memory or an I/O call failed | if it fails twice, raise `SPARK_DRIVER_MEMORY` or free disk space |
| `Watermarks:  not moved` in the summary | an incremental run failed: the watermarks stayed where they were | fix it and run again: the same records are read again (and merged once) |
| an incremental run reads 0 rows though data changed | nothing landed after the watermark's batch, or the rows' `updated_at` is not newer | land the data first (`--source files\|mysql`), or `--reset-watermarks` for a full load |
| `PermissionError: /data/...` | the container user (uid 1000) cannot write to `./data` | `sudo chown -R 1000 data/`, or set `DATA_DIR` |

To read one run's log: `jq -c 'select(.level != "INFO")' data/lake/logs/<run_id>.jsonl`; the last
run at a glance: `jq '{run_id, status, error, duration_seconds}' data/lake/logs/latest_run.json`.

## What each extractor checks

**File ingestion** reads each file once, then copies its bytes unchanged (and checks the copy's
SHA-256). It reports, and never fixes:

- the header or fields compared with the catalog (missing, unexpected);
- each column's type inferred from the data, compared with the expected type (`--show-types` prints them all);
- rows with a different number of fields from the header; JSON that does not parse; JSONL lines that are broken or cut off;
- rows holding bytes that are not UTF-8, and rows that look like mojibake.

A file is refused (ERROR) only if it is missing or cannot be read. A missing file fails that
dataset and the job's exit code, while the others still land.

**The MySQL extractor** runs the export's own queries (it imports them from
`backend/scripts/export_data.py`), so a full load writes byte-for-byte what `scripts.export_data`
writes. It streams rows (events are over a million) and reads each dataset in one consistent
snapshot.

## Concepts

**Why a read-only database user.** The principle of least privilege: give a job only the access it
needs. The extractor only reads, so `pipeline_reader` has `SELECT` on the shop's database and
nothing else, and every session is also set `READ ONLY`. If the extractor has a bug, the worst it
can do is run a slow query. It cannot change or delete the shop's data.
(`test_reader_cannot_write` checks this: an `INSERT` is refused with error 1142.)

**Why land data unchanged (Bronze).** The raw layer is an untouched copy of the source. If the
cleaning had happened during ingestion and a bug turned up in it later, the original data would be
gone. With raw copies, a fixed cleaning job can simply run again on the originals. The one
exception is R11: real mail-provider domains are rewritten during extraction, because personal data
must not reach the pipeline at all, not even its raw layer.

**Watermark-based incremental loads.** A full load reads the whole table every time, which gets
slow and expensive as tables grow. An incremental load reads only rows with
`updated_at > watermark`, the newest `updated_at` already landed. This is the simplest form of
change data capture (CDC). In this pipeline:

- the watermark is the newest `updated_at` actually landed, not the clock time of the run;
- it moves only after the file and manifest are written, so a failed run is simply done again next time;
- each dataset has its own watermark;
- a changed row comes again, with the same key, and later phases keep its newest version (R08).

The trade-offs:

- **It misses hard deletes.** A deleted row simply stops appearing. The shop never deletes rows
  (it sets `is_active = false`, which changes `updated_at`), so nothing is missed here. Log-based
  CDC, which reads the database's binary log, also sees deletes but is much more complex (phase B11).
- **`updated_at` has to be right.** It must change for everything the row contains. For example, a
  product's stock is the sum of its variants', so the products query takes the latest `updated_at`
  of the product, its variants and its categories; otherwise a stock change would be missed.
- **Late commits.** A transaction that commits after the extract, with an `updated_at` from before
  the watermark, would be skipped. A common fix is to re-read a small overlap window each time and
  let deduplication drop the repeats; this shop's writes are short, so it is not needed yet.

**Full load against incremental.** A full load is simple, always correct and slow on large tables.
An incremental load is fast and cheap, but misses deletes and needs careful watermarks. A common
production pattern mixes them: incremental every day, and a full load every week to catch
anything the incremental missed.

**Why structured JSON logs.** Plain text logs are for a person watching a terminal. JSON logs are
for machines: they can be parsed, filtered, counted and alerted on. In production they go to a log
service (CloudWatch, ELK, Datadog). The `run_id` ties every line of one run together, so "what
happened in last night's run" is one filter. Logs go to stderr; the summary table goes to stdout.

**Retries, only for transient errors.** A lost connection, a deadlock, a timeout or an HTTP 503 often
pass if you wait, so the job tries again after 1 s, 2 s and 4 s. A wrong password or a missing
table will not fix itself, so retrying would only delay the failure. A retry starts the dataset
again from scratch, so it never lands half a file.
