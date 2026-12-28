# RetailHub data platform: architecture

Part B of RetailHub takes the shop's data (MySQL, the exported files, the catalogue API) through a
data lake to reports. This document describes the design: the layers, the rules every job
follows, the tools at each stage, and the schema catalog. How to run each job is in
[`data-platform/README.md`](../data-platform/README.md); what each column means is in
[`data-dictionary.md`](data-dictionary.md).

Everything runs locally and free: the lake is a folder on your machine (`retailhub/data/`,
mounted at `/data` in the containers).

## Data lake and data warehouse

| | Data lake | Data warehouse |
| --- | --- | --- |
| Holds | Files of any shape: CSV, JSON, Parquet, logs, images | Tables with a fixed schema |
| Schema | Applied when the data is read (schema-on-read) | Enforced when it is written (schema-on-write) |
| Accepts | Everything, including data that is messy or not yet understood | Only data that fits the tables |
| Storage | Cheap object storage (S3) or a filesystem | A database engine (Redshift, Snowflake, BigQuery) |
| Good for | Keeping raw history, reprocessing, data science, big volumes | Fast, consistent SQL for reports and dashboards |
| Risk | Becomes a "data swamp" without a catalog and rules | Rigid; new sources need a design first |

They are not either-or. RetailHub uses a lake for everything up to the Gold layer, then queries it
like a warehouse: with DuckDB locally and Athena on AWS (phase B8). This combination is often
called a "lakehouse". The lake keeps every raw batch, so any table built from it can be rebuilt.

## The layers

```
data/
├── exports/                 the source system's output (phase B1): not part of the lake
├── lake/
│   ├── raw/                 Bronze
│   │   └── <dataset>/ingest_date=YYYY-MM-DD/batch_id=<UTC time>-<run>/<file> + _manifest.json
│   ├── processed/           Silver: customers, products, orders, payments, inventory, events
│   │   └── <dataset>/batch_id=<newest raw batch it was built from>/<dataset>.csv|.jsonl + _manifest.json
│   ├── analytics/           Gold: enriched_orders, daily_sales, monthly_sales, product_performance,
│   │                              customer_analysis, payment_analysis, inventory_status
│   └── rejected/            customers, products, orders, payments, inventory, events
│       └── <dataset>/batch_id=<the same>/<dataset>.csv|.jsonl + _manifest.json
├── test-lake/               a scratch lake for the dirty test files (raw, processed, rejected): never the real one
├── logs/                    <job>/<date>.jsonl log lines; runs.jsonl, one line per run
└── watermarks.json          where each incremental extract stopped
```

| Layer | Also called | What it holds | Written by | Phase |
| --- | --- | --- | --- | --- |
| `lake/raw/` | Bronze | Data exactly as it arrived, byte for byte, one folder per ingestion batch, with a manifest (source, rows, SHA-256, schema findings, run_id) | the extractors | B2, B3 |
| `lake/processed/` | Silver | The same datasets cleaned: typed per the catalog, cities standardised (R10), missing order amounts rebuilt (R09), duplicates removed (R08), every row carrying its run_id | the cleaning jobs | B5 |
| `lake/rejected/` | Quarantine | Rows that broke a rule, with their raw values plus `rule_id`, `reject_code`, `reject_reason`, `source_file`, `source_row`, `run_id`, `rejected_at`, so nothing is dropped silently | the cleaning jobs | B5 |
| `lake/analytics/` | Gold | Joined and aggregated datasets for reports (the seven listed above) | the transformation jobs | B6, B7 |

The exact folder of every dataset in every layer is in the catalog
(`get_location("orders", layer="processed")`), so no job hard-codes a path.
`python -m pipeline.common.lake` creates all of them (the extractors also do it whenever they
write to the lake).

`rejected/` has a folder for all six datasets, not only the four with the most cleaning rules:
events (bad timestamps, late arrivals) and inventory (negative stock) have rules that reject rows too.

### Why separate layers

- **Recovery.** If a cleaning rule turns out to be wrong, fix it and run the job again on raw.
  If cleaning had happened during ingestion, the original data would be gone.
- **Different users, different needs.** Raw is for the pipeline and for audits. Processed is for
  analysts and data scientists who want clean rows. Analytics is for dashboards that want small,
  fast tables.
- **Lineage.** Each layer is built only from the one before it, so every number in a report can be
  traced back through processed/ to a raw batch and its manifest.
- **Fault isolation.** A failed Gold job leaves Silver untouched; a broken raw batch is caught
  (rejected/, validation) before it reaches reports.
- **Cost and speed.** Heavy cleaning runs once into Silver, instead of every report repeating it.

## The lake rules

These are the conventions every job is written to follow. `pipeline/common/lake.py` states them
too. They are not enforced by the filesystem; tests and code review keep to them.

1. **Never overwrite raw.** Each ingestion writes a new
   `<dataset>/ingest_date=…/batch_id=…/` folder. A landed file is never changed, replaced or
   deleted, and a rerun lands beside the earlier batch. (Files are written as `*.partial` and
   renamed when complete, so a half-written file is never seen.)
2. **Write each layer only from the layer before it.** raw → processed and rejected → analytics.
   No job reads MySQL and writes processed/; no job reads raw/ and writes analytics/.
3. **Every output carries its run_id.** It is in each manifest, in every log line
   (`data/logs/<job>/<date>.jsonl`), and in the audit trail (`data/logs/runs.jsonl`, one line per
   run with its status, rows and paths). Every processed and rejected row carries it too.
4. **Processed and analytics outputs are idempotent per input partition.** Running a job again on
   the same input replaces that partition (written to a staging folder, then swapped in). It
   never appends the same rows twice and never rewrites the whole dataset. Raw is the exception,
   since it only grows (rule 1). The cleaning jobs (B5) name the partition after the newest raw
   batch they read, `batch_id=…`, not after their own run: a run_id is new on every run, so a
   partition named after it could never be "the same partition" on a rerun. The run that wrote
   it is in the manifest and in every row. A newer raw batch gives a new partition beside the old
   one; the newest partition is the current truth.

## Data flow

```
  SOURCES                     INGESTION (B2)                     THE LAKE  (data/lake/)
 ┌──────────────┐
 │ MySQL        │──mysql_extractor (full / incremental,──┐
 │ (the shop)   │   read-only user, watermarks)          │
 └──────┬───────┘                                        │
        │ scripts.export_data                            │      ┌──────────────────────────┐
        ▼                                                ├─────►│ raw/        (Bronze)     │
 ┌──────────────┐                                        │      │ unchanged, every batch   │
 │ data/exports │──file_ingestion (profile, copy bytes)──┤      │ kept, + _manifest.json   │
 └──────────────┘                                        │      └────────────┬─────────────┘
 ┌──────────────┐                                        │                   │  validate (B4):
 │ shop API     │──api_extractor (cursor pages)──────────┘                   │  raw vs catalog
 └──────────────┘                                                            ▼
                                                              cleaning jobs (B5, PySpark)
        ┌─────────────────────┐                               rules R01–R10, dedupe
        │ catalog/            │  get_schema()                       │            │
        │ schemas.yaml        │◄─ get_location() ── every job       ▼            ▼
        │ (metadata, no data) │                      ┌──────────────────┐ ┌──────────────────┐
        └─────────────────────┘                      │ processed/       │ │ rejected/        │
                                                     │ (Silver) clean   │ │ failed rows +    │
                                                     │ typed, deduped   │ │ rule_id, reason  │
                                                     └────────┬─────────┘ └──────────────────┘
                                                              │ transformation jobs (B6, B7)
                                                              ▼
                                                     ┌──────────────────┐
                                                     │ analytics/       │──► DuckDB / Athena (B8)
                                                     │ (Gold) joined,   │──► dashboards
                                                     │ aggregated       │
                                                     └──────────────────┘
        all jobs ──► data/logs/ (JSON lines with run_id; runs.jsonl audit trail)
```

## The stack

| Stage | Now | Later | Why |
| --- | --- | --- | --- |
| Extraction | Plain Python, SQLAlchemy 2 (sync, PyMySQL), httpx | the same | Extraction is I/O, not computation: streaming rows to a file needs no cluster |
| Cleaning and transformation | PySpark 3.5 (`local[*]`, Java 17), from B5 | the same code on AWS Glue or EMR | Rules over a million-plus events and joins across datasets; the same code runs on a laptop and on a cluster |
| Querying | (none yet) | DuckDB locally, Athena on AWS, from B8 | SQL straight over the lake's files, with no warehouse to load |
| Storage | The local filesystem (`data/lake/`) | S3 | The layout (`layer/dataset/partition=…/`) is the same as S3 object keys, so the move only changes the root |
| File formats | As received (CSV, JSON, JSONL) in raw; CSV and JSON lines in processed and rejected | Parquet in processed and analytics (B8) | Columnar, compressed, typed: much faster to query |
| Orchestration | A CLI runner (`docker compose run … python -m …`) | Glue Workflows or Step Functions | Each job is already one command with an exit code, which a scheduler can call |
| Metadata | `pipeline/catalog/schemas.yaml` | the Glue Data Catalog | The same idea: a table's schema and location, kept apart from its data |

### Why not MinIO yet

MinIO is an S3-compatible server you can run locally. It would make the lake look like S3, but
for now it would add a service to run, credentials to manage and an extra client library, and
it would not teach anything new. The filesystem already has the same layout
(`lake/raw/orders/ingest_date=…/`), and every path comes from one place (`DATA_DIR` and the
catalog). Moving to S3 (or MinIO) later means changing the storage root and the file-writing
calls, not the design. Object storage becomes worth adding when there is something that needs
it: Spark or Athena reading `s3://` paths (phases B8 onwards).

## ETL and ELT

- **ETL** (extract, transform, load): data is cleaned and reshaped *before* it is stored. Only
  the result is kept. This is the classic warehouse pattern, from when storage was expensive.
- **ELT** (extract, load, transform): data is stored *first, as it is*, and transformed later
  inside the platform. The raw data is always kept.

**RetailHub's pipeline is ELT.** The extractors only extract and load: they land the bytes
unchanged and report what they found, never fix it (the one exception is R11, which rewrites real
email domains during export because personal data must not enter the platform at all). Cleaning
and transformation happen later, from raw to processed to analytics. Storage is cheap now,
compute is elastic, and keeping the raw data means any mistake in a transformation can be fixed
and rerun.

## Why raw/ is separate from exports/

`data/exports/` is the **source system's output**: `scripts.export_data` overwrites it each time
it runs, and it belongs to the shop, not to the pipeline. `data/lake/raw/` is the **pipeline's
own record of what it received**:

- Exports are overwritten; raw keeps every batch, so we know what the data looked like on any day.
- Raw has a manifest per batch (when, from where, how many rows, SHA-256, findings, run_id);
  exports have none.
- Raw is filled from several sources (exports, MySQL, the API), so it is the one place to start from.
- In production the source would be another team's system or bucket that the pipeline cannot
  control. Copying into raw first decouples the two: the source can change or delete its files
  without losing ours.

## Schema evolution

Sources change their shape over time: a column is added, renamed, dropped or changes type. The
lake stores whatever arrives (schema-on-read), so a change never stops ingestion. It is the
validation step that notices it, compares it to the catalog, and tells someone. Then the change
is either accepted (update the catalog) or treated as a problem (fix the source).

| Change | What validation reports | Severity | Usual response |
| --- | --- | --- | --- |
| New column | `extra column: … (not in catalog)` | ⚠ warning: the data still has everything expected | Add it to the catalog (and to processed/ in B5) |
| Missing column | `missing column: …` | ✗ error: jobs that need it would break | Fix the source, or make the column `optional` / remove it in the catalog |
| Type change | `type mismatch: … expected integer, … values look like string` | ✗ error: casting would fail or lose data | Fix the source, or change the type in the catalog and the jobs |
| Column only in some files | (nothing, if marked `optional: true`) | ✓ | e.g. `received_at` in events, present only in files that model delivery |

**The test, run on 2026-12-28** with the real customers export (519 rows) in a scratch lake
outside `data/`, so no test batch stayed in the real raw layer:

| Step | Source file | Catalog | `validate --dataset customers` | Exit |
| --- | --- | --- | --- | --- |
| 1 | `loyalty_tier` added (bronze, silver, gold) | unchanged | ⚠ extra column: loyalty_tier (not in catalog) | 0 |
| 2 | the same batch | `loyalty_tier: string, nullable, allowed [bronze, silver, gold]` added | ✓ schema matches (12 columns, 519 rows) | 0 |
| 3 | `city` removed | original | ✗ missing column: city | 1 |
| 4 | `customer_id` as text (`C-00003`) | original | ✗ type mismatch: customer_id expected integer, 519 values look like string | 1 |
| 5 | the original export again | original | ✓ schema matches (11 columns, 519 rows) | 0 |

The four batches all stayed in the scratch raw layer (rule 1): the newest batch is what is
validated, the older ones are the history. `test_schema_evolution` in
`pipeline/tests/test_validate.py` runs the same steps on every test run. It also shows one thing
to watch out for: once `loyalty_tier` is in the catalog as required, *older* batches without it
fail with "missing column". When old files must still pass, a new column is added as
`optional: true` first.

## The catalog and the data

The catalog (`data-platform/pipeline/catalog/schemas.yaml`) holds **metadata**: for each dataset,
its file and format, its columns with type, nullability, primary key and allowed values, its
foreign keys, its business key, and its location in each layer. It holds no rows. The data is
the files in the lake. The two are kept apart on purpose:

- **One definition, many users.** Ingestion profiles files against the catalog, the validator
  checks batches against it, and the B5 cleaning jobs will read types and allowed values from it.
  A schema change is one edit, not a search through every job.
- **Questions without reading data.** "What columns does orders have?", "where is processed
  customers?" are answered by the catalog without opening a 450 MB file.
- **Discovery and governance.** Anyone can see what datasets exist, what they mean and how
  they connect (foreign keys), so the lake does not turn into a swamp of unexplained files.
- **The data can move; the catalog says where.** On AWS the same information goes into the Glue
  Data Catalog, which Athena and Spark read to find the S3 paths and schemas of tables.

`catalog.py` checks the catalog when it loads: every type is known, keys and foreign keys name
real columns, and every location sits inside its layer. `test_catalog_matches_the_export_columns`
fails if the export and the catalog drift apart.

```python
from pipeline.catalog import get_schema, get_location
get_schema("payments")["columns"]            # names, types, nullable, allowed values
get_location("orders", layer="processed")     # data/lake/processed/orders
```

### Schema-on-read and schema-on-write

- **Schema-on-write** (databases, warehouses): the schema is enforced as data is written. A
  row that does not fit is refused. Reads are fast and trustworthy, but every source must fit the
  schema first, and a change needs a migration.
- **Schema-on-read** (lakes): files are stored as they are, and a schema is applied when they are
  read. Ingestion never fails because of a new column, and raw history can be read again with a
  new schema. The price: problems appear later, at read time, unless something checks for them.

RetailHub uses both, at different layers. **Raw is schema-on-read**: anything lands, and the
catalog plus `pipeline.catalog.validate` check it afterwards. **Processed and analytics behave as
schema-on-write** (from B5): the cleaning jobs apply the catalog's types and rules, and send
anything that does not fit to `rejected/`, so the reporting layers only hold data that fits.

## Cleaning: raw to processed and rejected (phase B5)

Six PySpark jobs, one per dataset (`data-platform/pipeline/cleaning/`), all built on one base
class. Each job reads the newest full raw batch of its dataset (plus any incremental batches
after it), applies its rules, and writes two outputs:

```
raw/orders/…/batch_id=B/orders.csv   21,179 rows (dirty test data)
        │  rules in order: R01 → SCH01 → R02 → R07 → R05 → R03 → R04 → R09 → SCH03 → SCH02
        ├──► rejected/orders/batch_id=B/orders.csv      567 rows, each with the one rule it broke
        │  cast to the catalog's types; R10 cities; R09 rebuilds 154 missing amounts
        │  R08: one row per (order_id, line_no), the latest updated_at
        ├──► (411 duplicates removed, counted)
        ▼
processed/orders/batch_id=B/orders.csv  20,201 rows        21,179 = 20,201 + 567 + 411 ✓
```

**Every row is accounted for.** After each job, `input = valid + rejected + duplicates removed`,
with valid and rejected counted back from the files actually written. If the counts do not add
up, the job fails and its output is not published: the staging folder is deleted and the previous
partition stays as it was. On the dirty test data this holds for all six datasets, and all 54,110
defects in the generator's answer key are found, with no false positives
(`python -m pipeline.cleaning.verify_against_answer_key`; `test_answer_key.py` runs the same
check in CI on a small synthetic export).

**Why PySpark rather than pandas.** pandas holds the whole dataset in one process's memory:
fine for 20,000 orders, not for 20 million. Spark splits the work into partitions processed in
parallel, on the cores of one machine now (`local[*]`) and on the machines of a cluster later, with
the same code. The rules are written as Spark column expressions, not Python functions called row
by row, so they run inside Spark's engine; each rule also has a plain Python version
(`pipeline/common/cleaning_rules.py`), and the tests check that the two agree.

**Why reject instead of silently fixing.** A rejected row is visible: someone looks at it, finds
the bug in the source, and fixes it there. A silently "fixed" row hides the problem, and if the
fix was a guess, the reports are wrong without anyone knowing. So the jobs fix only what is known
and safe: city casing and known aliases (R10), and an order amount that can be worked out exactly
from quantity and price (R09, flagged `amount_recalculated`). A missing amount is never turned
into zero, and a payment amount, which cannot be worked out, is rejected.

**Why reconciliation matters.** The worst bug in a pipeline is silent data loss: 1,000 orders go
in, 999 come out, and nobody notices until a report is wrong. Checking the counts after every job
catches it at once, in the job that lost the row. Banks, exchanges and hospitals require exactly
this kind of control.

**Idempotency.** A job that fails halfway and is run again must give the same result, not double
the data. The jobs write to a staging folder, publish by renaming it over the partition for the
same input, and sort their output, so a rerun gives the same rows in the same order (only
`run_id` and `rejected_at` differ). `test_rerun_replaces_its_partition` checks this.

**Why a base class.** Every job does the same five steps: read, clean, deduplicate, write,
reconcile. `BaseCleaner.run()` does them in one place, so no job can skip reconciliation or write
differently; a job only lists its rules and fixes. In production the same place would also send
alerts and route rejected rows to a dead-letter queue for review.
