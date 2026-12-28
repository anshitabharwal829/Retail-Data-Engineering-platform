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
│   ├── processed/           Silver (Parquet, Snappy): customers, products, orders, payments, inventory, events
│   │   ├── <dataset>/batch_id=<newest raw batch it was built from>/part-….snappy.parquet + _manifest.json
│   │   └── events/event_year=YYYY/event_month=M/part-….snappy.parquet, events/_manifest.json   (partitioned, B8)
│   ├── analytics/           Gold (Parquet, Snappy): enriched-orders, order-payment-summary,
│   │   │                          star-schema/{fact_sales,dim_customer,dim_product,dim_date},
│   │   │                          daily-sales, monthly-sales, product-performance, customer-analysis,
│   │   │                          payment-analysis, payment-method-summary, inventory-status, low-stock-alerts
│   │   ├── <dataset>/batch_id=<the processed batch it was built from>/part-….snappy.parquet + _manifest.json
│   │   └── <dataset>/<year col>=YYYY/<month col>=M/part-….snappy.parquet + <dataset>/_manifest.json   (partitioned, B8)
│   └── rejected/            customers, products, orders, payments, inventory, events
│       └── <dataset>/batch_id=<the same>/<dataset>.csv|.jsonl + _manifest.json
│   └── logs/                <run_id>.jsonl per pipeline run; audit.jsonl (one record per run); latest_run.json (B10)
├── test-lake/               a scratch lake for the dirty test files (raw, processed, rejected): never the real one
├── logs/                    <job>/<date>.jsonl log lines; runs.jsonl, one line per run
└── watermarks.json          where each incremental extract stopped
```

| Layer | Also called | What it holds | Written by | Phase |
| --- | --- | --- | --- | --- |
| `lake/raw/` | Bronze | Data exactly as it arrived, byte for byte, one folder per ingestion batch, with a manifest (source, rows, SHA-256, schema findings, run_id) | the extractors | B2, B3 |
| `lake/processed/` | Silver | The same datasets cleaned: typed per the catalog, cities standardised (R10), missing order amounts rebuilt (R09), duplicates removed (R08), every row carrying its run_id; Parquet from B8 | the cleaning jobs | B5, B8 |
| `lake/rejected/` | Quarantine | Rows that broke a rule, with their raw values plus `rule_id`, `reject_code`, `reject_reason`, `source_file`, `source_row`, `run_id`, `rejected_at`, so nothing is dropped silently | the cleaning jobs | B5 |
| `lake/analytics/` | Gold | Joined data, the star schema and precomputed aggregates for reports (listed above), as Parquet | the transformation (B6) and aggregation (B7) jobs | B6, B7 |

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
   it is in the manifest and in every row. From B8, processed/ and analytics/ hold the **current
   build** of each dataset only: publishing the build from a newer raw batch removes the previous
   one (rejected/ still keeps a partition per batch). Each build is a full snapshot made from raw,
   which keeps every batch, so an earlier build can always be made again; and a query over
   `<dataset>/**/*.parquet` can never count two builds at once.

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
                                                              │ joins + star schema (B6),
                                                              │ aggregates, revenue rule R14 (B7)
                                                              ▼
                                                     ┌──────────────────┐
                                                     │ analytics/       │──► DuckDB / Athena (B8)
                                                     │ (Gold) joined,   │──► dashboards
                                                     │ aggregated       │
                                                     └──────────────────┘
        all jobs ──► data/logs/ (JSON lines with run_id; runs.jsonl audit trail)
        python -m pipeline ──► data/lake/logs/ (<run_id>.jsonl; audit.jsonl; latest_run.json) (B10)
        quality checks after cleaning, after the joins and after the aggregates (B10)
```

## The stack

| Stage | Now | Later | Why |
| --- | --- | --- | --- |
| Extraction | Plain Python, SQLAlchemy 2 (sync, PyMySQL), httpx | the same | Extraction is I/O, not computation: streaming rows to a file needs no cluster |
| Cleaning and transformation | PySpark 3.5 (`local[*]`, Java 17), from B5 | the same code on AWS Glue or EMR | Rules over a million-plus events and joins across datasets; the same code runs on a laptop and on a cluster |
| Querying | DuckDB (`python -m pipeline.query`), from B8 | Athena | SQL straight over the lake's files, with no warehouse to load |
| Storage | The local filesystem (`data/lake/`) | S3 | The layout (`layer/dataset/partition=…/`) is the same as S3 object keys, so the move only changes the root |
| File formats | As received (CSV, JSON, JSONL) in raw; Parquet (Snappy) in processed and analytics, large tables partitioned by month (B8); CSV and JSON lines in rejected | the same | Columnar, compressed, typed: much faster to query ([`performance.md`](performance.md)) |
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

## Joins and the star schema: processed to analytics (phase B6)

`python -m pipeline.transformation` reads the newest processed partition of orders, customers,
products and payments, and writes:

- **`enriched-orders`**: every order line with its customer and product, a wide table that a
  report can read without joining anything.
- **`order-payment-summary`**: one row per order, its payments summed up.
- **`star-schema/`**: the same sales as a fact table and three dimensions.

```
                         ┌──────────────────────┐
                         │ dim_date             │
                         │ date_key  PK (YYYYMMDD)
                         │ full_date, year,     │
                         │ month, day_of_week,  │
                         │ is_weekend, quarter… │
                         └──────────┬───────────┘
                                    │
┌──────────────────────┐   ┌────────┴─────────────┐   ┌──────────────────────┐
│ dim_customer         │   │ fact_sales           │   │ dim_product          │
│ customer_key  PK     ├───┤ sale_key        PK   ├───┤ product_key  PK      │
│ customer_id  (natural)   │ customer_key    FK   │   │ product_id  (natural)│
│ customer_name, email,│   │ product_key     FK   │   │ product_name,        │
│ city                 │   │ date_key        FK   │   │ category, price,     │
│ -1 = Unknown         │   │ order_id, line_no    │   │ active               │
└──────────────────────┘   │ quantity, unit_price,│   │ -1 = Unknown         │
                           │ discount_per_unit,   │   └──────────────────────┘
                           │ line_total (₹)       │
                           │ order_status, …      │
                           └──────────────────────┘
```

### Star schema and OLTP

The shop's MySQL database is an **OLTP** schema: normalised (an order, its items, its address, its
payments and the product's variants each in a table of their own) so that a write changes one row
in one place and stays consistent. That is right for taking orders and wrong for questions like
"revenue by category by month": they need five joins and scan everything.

A **star schema** is built for those reads. The measures sit in one central **fact** table, and
everything a report filters or groups by sits in a few wide, flat **dimension** tables, each one
join away. Dimensions repeat data on purpose (the category name is in every product row, not in a
table of its own): the warehouse is written once per run and read many times.

### Facts and dimensions

- A **fact** is something that happened and can be measured: a sale of a product, in an order,
  on a day. Its columns are the numbers to add up (`quantity`, `line_total`) and keys to the
  dimensions. It is long and narrow and grows with every sale.
- A **dimension** describes the who, what and when: the customer, the product, the date. It is
  short and wide and changes slowly. `dim_date` is generated, not read: one row per day, with the
  attributes reports group by (weekday, month name, weekend, quarter), so no query has to compute
  them. It runs 30 days past the first and last order on either side, so a report can show the
  quiet days around the data.

### The grain

The **grain** of a fact table is what one row stands for, decided before anything else. Here it is
**one order line** (`order_id`, `line_no`): the finest level the source has. From it any coarser
answer can be summed (orders, days, months, categories); a fact table at order grain could not say
which products sold. Each measure must be true at the grain: `line_total` is the line's amount, so
it can be summed. Payments are at **order** grain, so they are not columns of `fact_sales`
(joining them in would repeat a payment once per line); they get their own table at their own
grain, `order-payment-summary`.

### Surrogate and natural keys

`customer_id` and `product_id` are **natural keys**: the ids the shop uses. The dimensions also
have **surrogate keys** (`customer_key`, `product_key`, `sale_key`): numbers that belong to the
warehouse alone. They let the warehouse have rows the shop never had (the Unknown member, −1),
keep the facts independent of how the source numbers things, and are the hook for history later
(a slowly changing dimension keeps several rows for one customer, one per version, each with its
own key and the same `customer_id`). They are numbered in natural-key order, so the same input
gives the same keys on every run. `date_key` is a **smart key** (`20261228`): readable and
sortable, and a date never changes.

### LEFT JOIN and the Unknown member

Cleaning (R02) already rejects order lines whose customer or product does not exist, so in the
current data every line finds both. The joins do not rely on it: they are LEFT JOINs, so a line
that passed cleaning is never lost because a dimension row is missing (a customer deleted later, a
product cleaned out of processed/ while its orders stayed). Such a line keeps its revenue, gets
`customer_found` / `product_found = false` and `Unknown` names in `enriched-orders`, and points at
the dimension's **Unknown member** (key −1) in `fact_sales`. Reports then show the money under
"Unknown" instead of quietly dropping it, and an INNER JOIN from the fact to any dimension still
returns every fact row. The job logs a warning with the number of orphan lines and keys.

### The checks

- `enriched-orders` must have exactly as many rows as processed orders. A LEFT JOIN on a unique
  key cannot add or lose rows, so a mismatch means a dimension key is duplicated: the job fails.
- `order-payment-summary`'s `payment_count`s must add up to the processed payments.
- Every surrogate key is unique, both Unknown members exist, every key in `fact_sales` is found in
  its dimension, and `fact_sales` has as many rows as `enriched-orders`.

Every output is written to a staging folder, its rows counted back from the Parquet files and
compared with what was expected, and only then renamed into place (`pipeline/common/gold.py`).
Rerunning on the same processed batch replaces the partition.

## Aggregates: analytics to analytics (phase B7)

`python -m pipeline.aggregation` builds the report tables (listed in
[`data-dictionary.md`](data-dictionary.md#gold-datasets-datalakeanalytics-phases-b6-and-b7)): sales
per day, month, product and customer from `enriched-orders`; payments per day and method from
processed payments; stock levels and low-stock alerts from processed inventory and products.

### Why precompute aggregates

A dashboard asks the same few questions every time it opens: revenue today, this month against
last month, the top products. Answering them from 20,000 order lines (or, later, millions) on
every page load repeats the same scan; the aggregates answer them from 91 daily rows or 4 monthly
rows. They also pin each number down: "revenue on 1 December" is computed once, in one place,
with one rule, and every report that shows it shows the same value. The cost is that they are only
as fresh as the last run, and a new question that they do not cover still needs the fact table,
which is why `enriched-orders` and the star schema are kept too.

### One revenue rule

Revenue is defined once, as **R14**: the `line_total` of `PLACED`, `SHIPPED` and `DELIVERED` lines
(`apply_revenue_filter()` in `pipeline/common/revenue.py`). It is a business filter, not a cleaning
rule: cancelled and returned orders are valid, stay in processed/ and in `enriched-orders`, and
only leave the sum when revenue is aggregated. Every revenue aggregate calls the function, so no
table can quietly count cancelled orders.

### Reconciliation

The sales job does not publish anything unless all of these hold:

- revenue computed straight from `enriched-orders` with Spark SQL = `SUM(daily-sales.total_revenue)`
  = `SUM(monthly-sales…)` = `SUM(product-performance…)` = `SUM(customer-analysis…)`, to the paisa
  (decimals throughout, never floating point);
- the daily orders and units add up to the distinct orders and units in `enriched-orders`;
- three days (the first, the middle and the last) recalculated in plain Python from the order
  lines (IST date, R14, sums) match `daily-sales`. The values are logged.

The payment job checks that its counts add up to the processed payments, and the inventory job
that every inventory row has a status and every row with 10 or fewer units an alert.

### Dates

Business dates are Indian dates: the shop is in India, and an order at 23:30 IST belongs to that
day, even though in UTC (how every timestamp is stored) it is still 18:00 the same day, and an
order at 00:15 IST is 18:45 UTC the day before. Timestamps stay UTC everywhere; only the
`sale_date` / `payment_date` / `date_key` derived from them use Asia/Kolkata.

## File formats: why Parquet (phase B8)

The lake keeps three kinds of file, each for a reason:

| Layer | Format | Why |
| --- | --- | --- |
| raw | as received: CSV, JSON, JSON lines | Rule 1: raw is the source exactly as it came, byte for byte |
| rejected | CSV or JSON lines, as the source was | The failed rows' raw text, for a person to read and fix; no types to keep |
| processed, analytics | Parquet, Snappy | Read again and again, by Spark and by SQL engines |

Parquet is **columnar**: a query reads only the columns it names, and similar values stored
together compress well. It is **typed and self-describing**: the schema (decimal(12,2), timestamp,
boolean) is in the file, so nothing has to guess or re-parse types, which a CSV reader does on
every read. Files carry **statistics** (each block's minimum and maximum per column), so a filter
can skip blocks. And it is the common format of the tools RetailHub uses or will use: Spark,
DuckDB, pandas, Athena, Glue and Redshift Spectrum all read it natively. On this data Parquet is
about a tenth of the size of the same rows as CSV (processed events: 455 MB of raw JSON lines,
30 MB of Parquet), and faster to read. ORC did as well in the comparison; Parquet's wider support
decides it. **Snappy** is the codec: it compresses less than Gzip or Zstd but decompresses
fastest, and analytics data is read far more often than written. The measurements are in
[`performance.md`](performance.md).

Timestamps are written as standard Parquet microsecond timestamps in UTC
(`spark.sql.parquet.outputTimestampType = TIMESTAMP_MICROS`), not Spark's older INT96, so every
reader sees the same instant. Reading and writing are in one place, `pipeline/common/storage.py`:
write to a staging folder, count the rows back from the files with DuckDB (not with Spark, which
wrote them), compare with what the job expected, then rename into place.

## Partitioning and partition pruning (phase B8)

The large datasets are split into folders by month, Hive-style, with the value in the folder name:

```
analytics/enriched-orders/
├── _manifest.json                       batch_id, rows, files, partition_by, run_id, checks
└── order_year=2026/
    ├── order_month=9/part-….snappy.parquet     1,505 order lines
    ├── order_month=10/part-….snappy.parquet    6,769
    ├── order_month=11/part-….snappy.parquet    8,359
    └── order_month=12/part-….snappy.parquet    3,929
```

| Dataset | Partition columns |
| --- | --- |
| `processed/events` | `event_year`, `event_month` (from `event_timestamp`) |
| `analytics/enriched-orders`, `analytics/star-schema/fact_sales` | `order_year`, `order_month` (from `order_timestamp`) |
| `analytics/daily-sales` | `year`, `month` (from `sale_date`) |
| `analytics/payment-analysis` | `year`, `month` (from `payment_date`) |
| `analytics/monthly-sales` | `sale_year` |

The months are IST months, like every business date here, so a query's month and an aggregate's
month always agree. The dimensions and the other small tables are not partitioned: they are read
whole every time, and splitting a few hundred rows would only add files. The setting is
`partition_by` (and `partition_source`, the column the year and month come from) in the catalog;
the write step adds the columns and calls Spark's `partitionBy()`. The cleaning, join and
aggregation logic is the same as before.

A partitioned dataset has **no `batch_id` folder**: date folders inside batch folders would
multiply the number of small files, and a query on one month would still open every batch. The
batch is in the manifest and in a `batch_id` column in every row. The others keep
`<dataset>/batch_id=<B>/`.

**Partition pruning** is what the folders buy. A query that filters on the partition columns
(`WHERE order_year = 2026 AND order_month = 11`) lets the engine pick the matching folders from
their names and never open the others: one file of four here. A filter on another column, even
one that means the same thing (`date_trunc('month', order_timestamp) = …`), cannot prune, because
the engine would have to read the files to know. Athena does the same on S3, and bills by the
bytes it scans, so on AWS pruning is cost as well as speed. Month is the right size for this
data: a day would give folders of about 200 order lines, where opening a file costs more than
reading it.

## DuckDB: the local Athena (phase B8)

Athena is SQL over files in S3: no database to load, a table is a folder of Parquet, and it
prunes Hive partitions. **DuckDB** does the same locally, in-process, for free:

```sql
SELECT sale_date, total_revenue
FROM read_parquet('data/lake/analytics/daily-sales/**/*.parquet')
WHERE year = 2026 AND month = 11;
```

`pipeline/query/duckdb_engine.py` opens an in-memory DuckDB session over the lake and makes each
processed and analytics dataset a view under its catalog name (`daily_sales`, `fact_sales`,
`customers`, …). The session time zone is Asia/Kolkata, so a timestamp cast to a date gives the
shop's date. `python -m pipeline.query` is the shell (or runs a `.sql` file or a statement), and
`data-platform/sql/` holds the sample reports (revenue, products, customers, payments), each
written against `read_parquet()` paths so the same SQL runs in the DuckDB CLI on the host, in the
container, or with the paths changed to `s3://…`, in Athena.

Spark and DuckDB divide the work: Spark builds the lake (cleaning rules over a million events,
joins, the checks); DuckDB answers questions about it in milliseconds, without starting a JVM.

## SQL analysis (phase B9)

`data-platform/sql/` answers seven business questions, each query tagged with the question it
answers and whether it applies the revenue rule:

| # | Question | File |
| --- | --- | --- |
| 1 | Revenue by day, month and city, and the direct SQL sum next to the aggregate | `revenue_analysis.sql` |
| 2 | Top products and categories, by revenue and by units | `product_analysis.sql` |
| 3 | Most frequent customers, by orders and by spend | `customer_analysis.sql` |
| 4 | Payment failure percentage, overall and by method | `payment_analysis.sql` |
| 5 | Cancelled and returned orders: count, %, lost revenue, by month, product and city | `cancelled_returned_analysis.sql` |
| 6 | Low inventory (stock ≤ 10), with product name and category | `product_analysis.sql` |
| 7 | Month-over-month growth, computed from daily-sales | `revenue_analysis.sql` |

Every file starts with the R14 box, and every query says `-- Applies R14` or `-- Does NOT apply
R14 — …`. A query that reads order lines (enriched-orders) and applies R14 has the filter in its
own `WHERE`; one that reads an aggregate inherits it, and says so. Question 5 is the exception on
purpose: it is about the orders R14 leaves out, so revenue (R14) + lost revenue = the value of
every order line (₹21,256,110.52 + ₹1,096,585.10 + ₹391,992.33 on the current data).

Two layers computing the same number must agree: revenue by month straight from enriched-orders
equals monthly-sales to the paisa, and growth from daily-sales equals monthly-sales'
`revenue_growth_pct`. `tests/test_queries.py` checks each question on a seven-order lake whose
answers were worked out by hand. The answers on the real lake are saved by
`python -m pipeline.query.sample_results` in [`docs/sample-results/`](sample-results/) (queries
with a `-- Sample: <name>` line; email addresses masked).

## Monitoring and reliability (phase B10)

`python -m pipeline --all` (`pipeline/runner.py`) runs the stages in order, with the quality
checks after each:

```
cleaning ─► checks ─► transformation ─► checks ─► aggregation ─► checks ─► summary, audit record
   │ a failed job, or a failed error-severity check: stop here; earlier outputs stay published
   └ a transient error: wait 5 s, try the job once more
```

### Structured logs

Every job of a run logs JSON lines with the same `run_id` (`20261228-104959-e0c16514`: start time
in UTC, then 8 random hex digits) to the console and to `data/lake/logs/<run_id>.jsonl`. Each line
starts with the same six fields, then the job's own:

```json
{"timestamp": "2026-12-28T10:50:12.204Z", "level": "INFO", "job": "clean_orders", "run_id": "20261228-104959-e0c16514",
 "dataset": "orders", "message": "Cleaning completed", "input_count": 20562, "valid_count": 20562, "rejected_count": 0,
 "duplicate_count": 0, "duration_seconds": 6.1}
```

The jobs are `pipeline`, `clean_<dataset>`, `transformation`, `<sales|payments|inventory>_aggregation`
and `data_quality`. A failure's line on the console has its `error_type` and a one-line message;
the full traceback is only in the file, so the console stays readable and nothing is lost.
`StructuredLogger(job, run_id).log(level, message, dataset=…, **fields)` is the interface
(`common/logging_utils.py`); one line per line makes the file easy to `grep`, `jq` or load into a
log service (CloudWatch Logs Insights reads JSON lines as they are).

### The audit record

At the end of every run, successful or not, one record is appended to `data/lake/logs/audit.jsonl`
and the same record is written to `latest_run.json` (what a dashboard or an alert would read):
`run_id`, `started_at`, `finished_at`, `duration_seconds`, `status` (`SUCCESS`/`FAILED`), `error`
(with the failed stage, job and dataset), `from_stage`, `total_revenue`, and per stage:

- **cleaning**: per dataset `input`, `valid`, `rejected`, `duplicates`;
- **transformation**: enriched_orders `input`, `output`, `orphans`; the row counts of the star schema;
- **aggregation**: each output's rows;
- every quality check's result, and how many attempts each job took.

An audit trail answers "what ran, when, on what, with what result" without reading logs: the
record of a run that failed last night is there even if its log file was rotated.

### Quality checks

`pipeline/quality/data_quality.py` holds the checks (custom code, not Great Expectations). Each is
a `DataQualityCheck(name, severity, stage)` returning a `CheckResult(passed, message, details)`,
and runs as SQL in DuckDB over the published Parquet, the way a consumer would read it. Spark
builds the data, so a second engine checking it also catches a mistake in how it was written. An
**error** stops the pipeline; a **warning** is logged and the run goes on.

| Stage | Check | Severity |
| --- | --- | --- |
| cleaning | `required_fields_not_null`: every column the catalog marks NOT NULL | error |
| cleaning | `order_status_allowed`, `payment_status_allowed`: values in the catalog's list | error |
| cleaning | `unique_business_keys`: no business key twice, in all six datasets | error |
| cleaning | `order_timestamp_in_range`: from 2025-01-01 to now | error |
| cleaning | `orders_reference_customers`, `orders_reference_products`, `payments_reference_orders` | error |
| cleaning | `reject_rate_below_5_percent`: many rejects can mean the source changed | warning |
| transformation | `enriched_rows_equal_orders`: the LEFT JOINs neither lost nor added a line | error |
| transformation | `fact_keys_reference_dimensions`: every fact key is in its dimension | error |
| transformation | `fact_measures_not_null`: quantity, unit_price, line_total | error |
| transformation | `no_orphan_order_lines`: kept as Unknown (B6), but worth knowing | warning |
| aggregation | `daily_revenue_sums_to_monthly`: every month, to the paisa | error |
| aggregation | `monthly_revenue_sums_to_total`: months = enriched orders with R14 | error |
| aggregation | `no_negative_revenue`: in all four sales tables | error |
| aggregation | `payment_success_rate_between_0_and_1` | error |
| aggregation | `daily_sales_has_no_gaps`: a day without a sale usually means data did not arrive | warning |

The jobs already check their own outputs before publishing (reconciliation, counts, B5–B7). These
checks run after publishing, across datasets and stages, and are what a separate data-quality
service would run: they would also catch a file changed by hand or by another tool.

### Retry and recovery

A job that fails with a **transient** error is tried once more after 5 seconds: Spark out of
memory, a Java `IOException`, an `OSError` other than file-not-found or permission, a timeout or a
dropped connection (`runner.is_transient`, which also reads the Java exception behind a Py4J
error). Anything else (wrong data, a missing file, a bug) fails at once: trying again would give
the same answer. One retry, not three with backoff like the extractors: these jobs are local and
take seconds to minutes, so a second failure is not going to go away by waiting.

A failure stops the run with one line naming the stage, the job and the dataset:

```
transformation failed in job transformation on dataset products: GoldError: cannot read products in
/data/lake/processed/products/batch_id=…: Invalid Input Error: No magic bytes found at end of file '…'
```

Every stage publishes only complete outputs (stage → count back → rename), and a later stage never
deletes what an earlier one published. So when a run fails at transformation, `processed/` holds
the cleaned data from that same run, and after the cause is fixed, the run starts again where it
stopped:

```bash
docker compose run --rm pipeline python -m pipeline --from transformation
```

`--from` takes `cleaning`, `transformation`, `aggregation` or `quality`, and skips the stages
before it: they read the lake as it is (`quality` runs only the checks, all 18). The audit record
says which stage a run started from.

### Idempotent reruns

Running the pipeline twice on the same raw data gives the same outputs, row for row, apart from
`run_id`, the batch ids and the timestamps of the run (`test_a_rerun_gives_the_same_outputs`
compares every processed and analytics dataset). Each output replaces the build before it; nothing
is appended twice. On AWS this is what lets a Step Functions or Airflow task be retried safely.

## Incremental loading and CDC (phase B11)

A full run reads every raw batch and rebuilds processed/ from scratch. That is simple and always
right, but it does work in proportion to all the data ever landed, not to what changed. An
incremental run does work in proportion to the change: on the real data, after a simulated day of
changes, cleaning read 20 rows instead of about 1.2 million (7 customers, 3 products, 10 order
lines), and the next run, with no changes, read 0 and gave the same output.

### The watermark store

`<lake>/state/watermarks.json` (`pipeline/incremental/watermark.py`) records, per dataset, how far
processing has got:

```json
"orders": {
  "last_watermark": "2026-12-28T12:37:40.000000Z",
  "last_batch": "ingest_date=2026-12-28/batch_id=20261228T123801Z-e6d5536a",
  "last_run_id": "20261228-123954-778a16a6",
  "last_run_at": "2026-12-28T12:39:57.845461Z",
  "rows_processed": 0,
  "mode": "unchanged"
}
```

(After a run that found nothing new: the watermark stays, the run that checked is recorded.)

`last_watermark` is the newest `updated_at` in processed/; `last_batch` the newest raw batch read.

- **No watermark** (the first run, or after `--reset-watermarks`): a full load, which then saves one.
- **A watermark:** read only the raw batches landed after `last_batch`, and of their rows only those
  with `updated_at > last_watermark`. The MySQL extractor asks the database for the same rows:
  `WHERE updated_at > :watermark` (for orders, the greatest `updated_at` of the order and its
  items, which the export query already computes).
- **It moves last.** The runner saves the new watermarks only after every stage and every check
  has passed. A run that fails anywhere leaves them where they were, so the next run reads the
  same records again. That is safe because of the merge below.
- **Atomic.** The file is written to a temporary file and renamed: a crash leaves the old store or
  the new one, never half of each.

`--mode auto` is full on a lake without a store and incremental after that, so the same command
works the first day and every day after.

### Merging into processed/: partition overwrite with deduplication

For each dataset with something new, cleaning (`BaseCleaner.run(..., since=watermark)`):

1. reads the new raw rows (after the watermark);
2. cleans them with exactly the rules of a full run (rejects go to rejected/ as usual);
3. reads the current processed build;
4. unions existing + new;
5. keeps one row per business key, the latest `updated_at` winning (on a tie the existing row
   stays, so a redelivered row changes nothing, not even its `run_id`);
6. writes the result as the new build (staged, counted back, then swapped in).

Step 5 makes the merge idempotent: reading the same records twice gives the same output.
The reconciliation splits in two. For the batch, input = valid + rejected + duplicates still
holds. For the merge, `merged_output = new_valid + updated + unchanged` is checked against the
rows counted back from the files. The run logs both:
`incremental: 10 read, 10 new, 0 updated, 20,562 unchanged → 20,572 rows`.

### Then rebuild what is downstream

Joins, the star schema and the aggregates are rebuilt from the whole of processed/ on every run.
Only cleaning is incremental. This is the simple, correct choice: a customer who moves city must
show the new city on every one of their orders in enriched-orders, not just the new ones, and a
new order changes its day's sales, its month, its product's and its customer's totals. Rebuilding
the Gold layer here takes about 40 seconds.

A truly incremental Gold layer would recompute only the affected partitions: the days and months
of the new orders, the products and customers they touch, the enriched orders of changed
customers and products. That is an optimisation for when the rebuild gets slow, not built yet. A
cheaper first step would be to skip the rebuild entirely when cleaning found nothing new.

### Ingestion modes

```bash
python -m pipeline.ingestion --mode full|incremental|auto [--source files|mysql]
python -m pipeline --all --mode incremental --source mysql     # land, then process, in one run
```

- **MySQL:** a real incremental read, with the pipeline's watermark (above).
- **Files:** a file cannot be asked for "rows changed since". Timestamped increments next to the
  export (`orders_20261228T120000Z.csv` beside `orders.csv`) land as incremental batches, each
  once. The export file itself is overwritten by every export, so it lands only if it changed (a
  different SHA-256), and then whole: there is no way to read only the new rows of an overwritten
  CSV. That is a full re-read of the source, but the work after it stays incremental, because
  cleaning keeps only the rows with `updated_at` after the watermark.

`python -m pipeline.incremental.simulate_changes --lake-dir data/lake --seed 42` simulates a day
in the shop as incremental raw batches: 5 customers move city, 3 products cost 10% more, 10 new
orders by existing customers for existing products, 2 new customers.

### This is CDC: change data capture by polling

CDC means capturing the changes in a source system (inserts, updates, deletes) instead of copying
all of it each time.

- **Polling-based CDC** (what this pipeline does): ask for `WHERE updated_at > watermark` on a
  schedule. It works with any database and a read-only user, and needs nothing installed next to
  the database. It catches inserts and updates. Its limits:
  - **It misses deletes.** A deleted row simply stops appearing. The shop never deletes (it
    deactivates, which changes `updated_at`), so nothing is lost here; but a hard delete in MySQL
    would stay in the lake forever. The usual fixes are soft deletes in the source, or a periodic
    full compare of the keys.
  - **Polling lag.** A change is seen at the next run, not when it happens.
  - **It trusts `updated_at`.** A change that does not touch `updated_at` is invisible, and a
    transaction that commits after a run with an `updated_at` from before it is skipped (fix:
    re-read a small overlap window; the merge drops the repeats).
  - **Late events.** An event that arrives days late with an old timestamp is older than the
    watermark and skipped by an incremental run (a full run picks it up).
- **Log-based CDC** (what production systems use): read the database's own transaction log
  (MySQL's binlog, Postgres's WAL) with a tool such as Debezium or Maxwell, usually into Kafka.
  Every insert, update and delete arrives within seconds, in commit order, without querying the
  tables. It needs more access (replication privileges, row-based binlog) and more
  infrastructure. It is the natural next step, not built here.

Polling fits this project: the stack already has a read-only MySQL user, the pattern is easy to
see and test, and it handles the shop's inserts and updates correctly.

## Slowly changing dimensions: SCD Type 2 (designed, not built)

`dim_customer` today is **SCD Type 1**: one row per customer, overwritten when they change.
When a customer moves from Mumbai to Pune, every one of their past orders now reports Pune, and
"revenue by city in October" changes after the fact. Sometimes that is what you want (the
customer's current city); often it is not (where the sale happened).

**SCD Type 2** keeps history: a change closes the old row and opens a new one.

```
customer_key | customer_id | customer_name | city   | valid_from          | valid_to            | is_current
1            | 3           | Charu Customer| Mumbai | 2026-03-06T18:30:00 | 2026-12-15T10:30:00 | false
520          | 3           | Charu Customer| Pune   | 2026-12-15T10:30:00 | NULL                | true
```

How it would be built here:

1. Only tracked columns open a new version (city, state, pincode); others (a phone number)
   overwrite the current row (Type 1 for those columns).
2. On each run, compare processed/customers with the current rows of dim_customer by
   `customer_id`. For a customer whose tracked columns changed: set the current row's `valid_to`
   to the change's `updated_at` and `is_current = false`, and add a row with a new
   `customer_key`, `valid_from` = that time, `valid_to = NULL`, `is_current = true`. New
   customers get a first row.
3. Facts join on the natural key and the time:
   `order_timestamp >= valid_from AND (order_timestamp < valid_to OR valid_to IS NULL)`, so each
   order line gets the key of the version that was current when it was placed.
4. Reports choose: join `is_current` rows for "today's view", or the fact's own key for "as it
   was".

The dimension then depends on its own past (it can no longer be rebuilt from processed/ alone,
which keeps only the latest version), so it would be stored like the watermarks: a table that a
run reads, extends and writes back, with the same staging and swap.

## Analytics API and dashboard (phase B12)

The Gold layer is meant to be read. The backend reads it in place, with DuckDB, and the admin
pages show it:

```
data/lake/analytics/*.parquet ──► DuckDB (in the API process) ──► /api/v1/analytics/* ──► React: Data platform, Pipeline monitor
data/lake/logs/latest_run.json, audit.jsonl ─────────────────────┘
```

- **No loading step.** The API runs SQL over `read_parquet('/data/lake/analytics/…/**/*.parquet')`
  (`backend/app/services/lake.py`). No second database, no ETL into MySQL: the Parquet files are
  the warehouse, as they would be for Athena in S3.
- **Cached for 5 minutes** (`LAKE_CACHE_SECONDS`): the files only change when the pipeline runs.
  The dashboard's TanStack Query cache uses the same 5 minutes.
- **An empty lake is not an error**: the lists come back empty with `X-Lake-Status` saying why,
  and the pages say "run the pipeline".
- **Admin only**, like the rest of the admin API.

| Endpoint | From |
| --- | --- |
| `GET /api/v1/analytics/revenue/daily?start_date=&end_date=&days=30` | daily-sales (default: the last 30 days of the data) |
| `GET /api/v1/analytics/revenue/monthly` | monthly-sales, with month-over-month growth |
| `GET /api/v1/analytics/products/top?limit=10&by=revenue\|quantity` | product-performance |
| `GET /api/v1/analytics/customers/top?limit=10` | customer-analysis (no email addresses) |
| `GET /api/v1/analytics/payments/summary` | payment-method-summary |
| `GET /api/v1/analytics/inventory/alerts` | low-stock-alerts, emptiest first |
| `GET /api/v1/analytics/pipeline/status` | logs/latest_run.json |
| `GET /api/v1/analytics/pipeline/runs?limit=10` | logs/audit.jsonl, newest first, with stages |
| `GET /api/v1/analytics/pipeline/rejections` | the processed manifests: rows in and out, rejects by rule |

The prefix is `/api/v1/analytics` like every other route of the API (the prompt's `/api/analytics`
plus the version). The admin's existing **Analytics** page (phase A6) still reads MySQL live; the
new **Data platform** page reads the lake as of the last run, and **Pipeline** lists the runs.

## Batch and streaming (not built)

Everything here is batch: the pipeline runs, reads what landed, and the dashboard is as fresh as
the last run. A streaming path for the website events would put Kafka between the site and the
lake (a producer publishes each event to a `website-events` topic; a consumer applies the same
cleaning rules and writes small Parquet files every few seconds). The trade-off:

| | Batch (built) | Streaming (not built) |
| --- | --- | --- |
| Freshness | as of the last run | seconds |
| Cost and moving parts | a container that runs and stops | a broker and consumers running all the time |
| Late and duplicate data | the next run, and R08 deduplication, handle them | watermarks and windows in the stream processor |
| Reprocessing | run again from raw/ | replay the topic, or fall back to batch |
| Right for | daily reports, aggregates, the star schema | live dashboards, alerts, fraud checks |

For a shop this size, a nightly (or hourly) incremental batch is enough; streaming would be worth
it for live stock alerts or fraud detection.

## The whole system

```
 Shopper ──► React site ──► FastAPI ──► MySQL (source of truth)
                                            │
             ┌──────────────────────────────┤ read-only user (pipeline_reader)
             │ export files (B1)            │ incremental extract: WHERE updated_at > watermark (B2, B11)
             ▼                              ▼
        data/exports/ ──► file ingestion ──► raw/ (Bronze: every batch as it arrived)
                                              │ cleaning, PySpark: rules R01–R12, rejects, dedup; incremental merge (B5, B11)
                                              ▼
                                   processed/ (Silver, Parquet) + rejected/
                                              │ joins and star schema (B6)
                                              ▼
                                   analytics/ (Gold, partitioned Parquet): enriched orders, facts, dimensions,
                                              │ daily/monthly sales, products, customers, payments, inventory (B7, B8)
                                              │ quality checks after every stage; logs, audit, watermarks (B10, B11)
                                              ▼
                               DuckDB ──► SQL reports, sample results (B8, B9)
                                  └─────► FastAPI /api/v1/analytics ──► admin Data platform and Pipeline pages (B12)
```

