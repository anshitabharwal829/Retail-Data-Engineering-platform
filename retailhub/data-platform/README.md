# RetailHub data platform

Part B of the project: a data pipeline built on the shop's data. Plain Python for now; PySpark,
DuckDB and object storage come in later phases. Everything runs locally and is free.

| Phase | What | Status |
| --- | --- | --- |
| B1 | Source files, dirty test data, data dictionary (`backend/scripts/`, `docs/data-dictionary.md`) | done |
| B2 | Source extractors into the landing zone (`pipeline/ingestion/`) | done |

## Running it

The pipeline has its own container. `docker compose up` does not start it; each job is a
`docker compose run`. Files are in `retailhub/data/` on your machine (`/data` in the container).

```bash
# Once, on an existing database: the read-only user (new databases get it automatically)
docker compose exec mysql bash /docker-entrypoint-initdb.d/02-pipeline-reader.sh

# Land the exported files (B1) unchanged
docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion
docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion --source-dir /data/dirty
docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion --dataset customers --show-types

# Extract straight from MySQL
docker compose run --rm pipeline python -m pipeline.ingestion.mysql_extractor                # full load
docker compose run --rm pipeline python -m pipeline.ingestion.mysql_extractor --incremental  # only changes

# Optional: the catalogue through the shop's API
docker compose run --rm pipeline python -m pipeline.ingestion.api_extractor

# Tests, lint, types
docker compose run --rm pipeline pytest
docker compose run --rm pipeline sh -c "ruff check . && mypy"
```

Settings come from environment variables (docker-compose passes `.env`): `PIPELINE_DB_USER`,
`PIPELINE_DB_PASSWORD`, `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `DATA_DIR` (and optionally
`SOURCE_DIR`, `LANDING_DIR`, `WATERMARK_FILE`, `API_BASE_URL`). There are no credentials in the code.

## Layout

```
pipeline/
├── common/
│   ├── config.py          settings from the environment
│   ├── logging_utils.py   JSON log lines with run_id, job_name, dataset, timestamp
│   ├── retry.py           backoff 1 s, 2 s, 4 s on transient errors only
│   ├── schemas.py         the expected columns and types of each source file
│   ├── landing.py         landing paths, manifests, checksums
│   └── report.py          the summary table
├── ingestion/
│   ├── file_ingestion.py  exported files → landing
│   ├── mysql_extractor.py MySQL → landing, full or incremental
│   └── api_extractor.py   catalogue API → landing (optional path)
└── tests/
```

## The landing zone

```
data/landing/<dataset>/ingest_date=2026-12-28/batch_id=20261228T062651Z-9fa268f4/
    orders.csv          the data, exactly as it arrived
    _manifest.json      source, mode, rows, bytes, SHA-256, schema findings, watermark range
data/watermarks.json    where each dataset's incremental extract stopped
```

- **`ingest_date`** is the day it was landed (UTC). It is not the day the data is about: that is
  for the cleaning and partitioning phases to work out from the rows themselves.
- **`batch_id`** keeps every run. An incremental after a full load, or the dirty files after the
  clean ones, land beside the earlier run and never replace it. One run uses one `batch_id`
  across all datasets, so a run's files are easy to find together.
- **The manifest** says what is in the batch and whether it was checked, without opening the
  data. Later phases read it to decide what to process.

## What each extractor checks

**File ingestion** reads each file once, then copies its bytes unchanged (and checks the copy's
SHA-256). It reports, and never fixes:

- the header or fields compared with the expected schema (missing, unexpected);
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

**Why land data unchanged (Bronze).** The landing zone is an untouched copy of the source. If the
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
