# Performance: file formats, compression and partitioning (phase B8)

How the lake stores its data and why, measured on the lake's own data. The two tables below are
written by the benchmark; rerun it to refresh them:

```bash
docker compose run --rm -T -v ./docs:/docs pipeline python -m pipeline.benchmarks.format_comparison --update-doc /docs/performance.md
```

It reads `analytics/enriched-orders` (every order line), writes it in each format to the scratch
folder `data/benchmarks/` (outside the lake), and reads it back with Spark. All amounts in the
data are ₹. At ~20,000 rows every timing is a fraction of a second and varies from run to run by
tens of milliseconds; the sizes, file counts and row counts are exact, and they are what grows
with the data.

## Formats and compression

<!-- format-comparison:start -->
Measured 2026-12-28 on 20,562 rows of `enriched-orders` (24 columns), Spark 3.5.10 `local[*]` on 8 CPUs, median of 3 runs. The filter keeps 2026-11 (8,359 rows).

| Format | Compression | Size | vs CSV | Write (s) | Read + count (s) | Filter one month (s) | Schema embedded | Columnar |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| CSV | none | 5.33 MB | 100% | 0.73 | 0.193 | 0.201 | no | no |
| JSON (lines) | none | 11.99 MB | 225% | 0.31 | 0.301 | 0.226 | no | no |
| Parquet + Snappy | snappy | 610.4 KB | 11% | 0.48 | 0.143 | 0.171 | yes | yes |
| Parquet + Gzip | gzip | 476.8 KB | 9% | 0.33 | 0.132 | 0.141 | yes | yes |
| Parquet + Zstd | zstd | 494.3 KB | 9% | 0.22 | 0.132 | 0.126 | yes | yes |
| ORC + Snappy | snappy | 573.1 KB | 11% | 0.42 | 0.117 | 0.133 | yes | yes |
| Avro + Snappy | snappy | 1.13 MB | 21% | 0.45 | 0.189 | 0.121 | yes | no |
<!-- format-comparison:end -->

What the table shows:

- **Size.** The columnar formats are about a tenth of CSV and a twentieth of JSON. JSON repeats
  every column name in every row; CSV writes every number and timestamp as text. Parquet and ORC
  store each column's values together, typed (a decimal in a few bytes, not as `"1645.99"`), and
  encode repeats (`order_status` has five values, `city` forty): dictionary and run-length encoding
  shrink a column before compression even starts.
- **Read + count.** Parquet and ORC answer `count()` from the row counts in the file's footer
  without reading the data; CSV and JSON must parse every line.
- **Filter one month.** A columnar reader reads only the columns the query needs
  (`order_year`, `order_month` here) and can skip blocks whose min/max statistics rule them out.
  CSV and JSON read every byte of every row.
- **Avro** is compressed and carries its schema, but stores whole rows: about twice the size of
  Parquet, and a filter still reads every column.

### Columnar and row-oriented formats

A **row-oriented** file (CSV, JSON, Avro) stores one record after another: all of order line 1,
then all of order line 2. Writing or reading a whole record is cheap, which suits streaming
(Kafka messages) and moving rows between systems. A **columnar** file (Parquet, ORC) stores the
file in blocks (row groups, stripes) and inside each block all values of one column together:
every `line_total`, then every `city`. An analytics query touches a few columns of many rows
(`SUM(line_total) … GROUP BY city`), so it reads two columns and skips the other twenty-two, and
similar values side by side compress far better. Each block also records each column's minimum and
maximum, so a filter can skip blocks without decoding them.

### When to use which

| Format | Use it for | Avoid it for |
| --- | --- | --- |
| **CSV** | Exchanging data with people and tools that know nothing else (spreadsheets, the source exports), small files | Anything queried repeatedly: no types, no schema, no compression, every query parses everything |
| **JSON / JSON lines** | Nested or irregular records (events, API responses), logs, raw landing | Analytics at scale: the largest and slowest here |
| **Parquet** | The analytics layers: what Spark, DuckDB, Athena, Redshift Spectrum, BigQuery and pandas all read natively | Row-at-a-time writes and updates (files are written whole) |
| **ORC** | The same job as Parquet, in the Hive ecosystem (Hive ACID tables need it) | Tools outside Hadoop: support is narrower than Parquet's |
| **Avro** | Row-by-row pipelines: Kafka messages, change-data-capture, schemas that evolve (it stores the writer's schema and resolves old against new) | Analytics queries: row storage, larger, reads every column |

RetailHub keeps **raw** exactly as it arrived (CSV, JSON, JSON lines: the lake never rewrites its
sources), keeps **rejected** as CSV / JSON lines (the failed rows' raw text, for a person to read),
and stores **processed** and **analytics** as Parquet. ORC was as small and as fast here; Parquet
wins on what can read it (DuckDB and Athena among them) and is the default of Spark and of every
engine RetailHub uses.

### Compression

Compression trades CPU time for bytes. On this data:

- **Snappy** (the lake's codec, and Spark's default for Parquet) compresses least of the three
  but decompresses fastest, with little CPU. Analytics reads data far more often than it writes
  it, so decompression speed is what every query pays.
- **Gzip** gives the smallest files of the classic codecs but is slow to compress and to
  decompress: a fit for archives and cold data that is rarely read.
- **Zstd** is close to Gzip in size and close to Snappy in speed: the modern default where every
  reader supports it (Spark 3, DuckDB and Athena all do). Moving the lake to it is a one-line change
  (`compression` in `pipeline/common/storage.py`).

Parquet compresses each column chunk separately, after its encodings, so all three codecs start
from data that is already compact; that is why the gaps between them are small next to the gap
between any of them and CSV.

## Partitioning and partition pruning

<!-- partition-pruning:start -->
DuckDB, the same question three ways: order lines and revenue (R14 not applied: all statuses) for 2026-11. `enriched-orders` is partitioned by `order_year` / `order_month` (4 files).

| Data | Filter | Files read | Rows in the files read | Size of the files read | Time (s) | Rows found |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| one file, not partitioned | `date_trunc('month', order_timestamp) = TIMESTAMPTZ '2026-11-01 00:00:00+05:30'` | 1 of 1 | 20,562 | 610.4 KB | 0.0029 | 8,359 |
| partitioned, filter on order_timestamp | `date_trunc('month', order_timestamp) = TIMESTAMPTZ '2026-11-01 00:00:00+05:30'` | 4 of 4 | 20,562 | 660.8 KB | 0.0033 | 8,359 |
| partitioned, filter on the partition columns | `order_year = 2026 AND order_month = 11` | 1 of 4 | 8,359 | 257.6 KB | 0.0023 | 8,359 |
<!-- partition-pruning:end -->

**Partition pruning** is the query engine skipping whole folders. A dataset partitioned by
`order_year` and `order_month` is stored as `order_year=2026/order_month=11/…`: the value is in
the folder name (Hive-style), not repeated in the files. When a query filters on those columns,
the engine lists the folders, keeps the ones that match and never opens the rest. In the table, a
filter on the partition columns opens one file of four. The same month asked for through
`order_timestamp` opens all four: the engine cannot know which folder holds November without
reading the files, because the folders are named after `order_month`, not the timestamp.

At this size every query takes milliseconds either way. The point is the proportion: with one
month asked of four, three quarters of the data is never read. On S3 with Athena, which bills by
the bytes scanned, that is three quarters of the bill; with years of data, a one-month query reads
one part in thirty-six or more. To benefit, a query must filter on the partition columns themselves
(`WHERE order_year = 2026 AND order_month = 11`), not on an expression of another column.

### What is partitioned, and what is not

| Dataset | Partitioned by | Why |
| --- | --- | --- |
| `processed/events` | `event_year`, `event_month` | The largest dataset by far (over a million rows) |
| `analytics/enriched-orders` | `order_year`, `order_month` | The largest analytics table; reports ask for date ranges |
| `analytics/star-schema/fact_sales` | `order_year`, `order_month` | The same rows as enriched-orders |
| `analytics/daily-sales` | `year`, `month` | Dashboards ask for date ranges |
| `analytics/payment-analysis` | `year`, `month` | The same, for payments |
| `analytics/monthly-sales` | `sale_year` | One level is enough |
| everything else | (not partitioned) | Small (dimensions, customers, products, inventory, the per-product and per-customer tables) and always read whole |

The months are Indian (IST) months, the same as the aggregates' dates. The granularity is a month:
daily folders would hold about 200 order lines each, so a query would spend more time opening
files than reading them (the "small files problem"). The aim is partitions of thousands of rows at
least, and, at scale, files of 100 MB or more. By that measure `daily-sales` (about 30 rows a
month), `monthly-sales` and `payment-analysis` are too small to need partitions today; they are
partitioned because dashboards filter them by date and they will grow, and the layout stays the
same when they do. Partitioning is set per dataset by `partition_by` in the catalog
(`pipeline/catalog/schemas.yaml`), so undoing it for one of them is a one-line change.

A partitioned dataset has no `batch_id` folder: the batch is in every row and in the manifest.
Nesting date folders inside batch folders would multiply the files, and a query filtering on the
date would still have to open every batch.
