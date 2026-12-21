# Retail Data Engineering & Analytics Platform

## 1. Project Overview

**Project name:** Retail Data Engineering & Analytics Platform\
**Repository name:** `retail-data-engineering-platform`\
**Level:** Beginner to Intermediate, with production-oriented
extensions\
**Primary cloud platform:** AWS\
**Primary ETL service:** AWS Glue\
**Processing language:** Python and PySpark\
**Storage:** Amazon S3\
**Analytics:** Amazon Athena\
**Optional data warehouse:** Amazon Redshift

### Business scenario

Build a data platform for a fictional e-commerce retailer. The company
receives customer, product, order, payment, inventory, and
website-activity data from multiple systems and in different formats.

The platform will ingest the data, store the original files, clean and
transform records, combine related datasets, organize the results for
efficient querying, and expose business analytics.

The project should answer questions such as:

-   What is total revenue by day, month, and city?
-   Which products and categories sell the most?
-   Which customers place the most orders?
-   What percentage of payments fail?
-   How many orders are cancelled or returned?
-   Which products have low inventory?
-   How does revenue change month over month?

## 2. Project Goals

By completing this project, you should be able to:

1.  Explain and implement the Extract, Transform, Load (ETL) process.
2.  Ingest data from files, relational databases, and APIs.
3.  Work with structured and semi-structured data.
4.  Build an Amazon S3 data lake.
5.  Use AWS Glue Crawlers and the Glue Data Catalog.
6.  Develop ETL jobs using PySpark.
7.  Clean, validate, enrich, aggregate, and join datasets.
8.  Store analytical data in columnar formats such as Parquet.
9.  Partition datasets and understand partition pruning.
10. Query processed data with Amazon Athena.
11. Apply IAM least-privilege permissions.
12. Add logging, monitoring, error handling, and data-quality checks.
13. Implement incremental ingestion and safe reruns.
14. Document a complete data pipeline and its architecture.

## 3. High-Level Architecture

``` text
Data Sources
  |-- MySQL: orders
  |-- CSV: customers, payments, inventory
  |-- JSON: products, website events
  |-- REST API: optional external data
  |-- SFTP: optional file delivery
          |
          v
     Data Ingestion
          |
          v
     Amazon S3 Data Lake
       |-- Raw / Bronze
       |-- Processed / Silver
       |-- Analytics / Gold
       |-- Rejected records
          |
          v
       AWS Glue
       |-- Crawlers
       |-- Data Catalog
       |-- PySpark ETL jobs
       |-- Schema and partition management
          |
          v
     Processed Parquet datasets
          |
          v
      Amazon Athena
          |
          v
   Business queries and reports
          |
          v
 Optional dashboard / Redshift
```

### Main data flow

1.  Extract data from the source systems.
2.  Preserve the original input in the S3 raw layer.
3.  Discover schemas and register metadata using Glue Crawlers.
4.  Run Glue ETL jobs to validate and transform the data.
5.  Store clean datasets in the processed layer.
6.  Join and aggregate datasets for business analytics.
7.  Write analytical outputs in Parquet, partitioned where appropriate.
8.  Query the outputs with Athena.
9.  Monitor job execution and data quality.

## 4. Datasets and Data Model

Use fictional data only. Do not put real customer personal information
or credentials in the repository.

  -----------------------------------------------------------------------
  Dataset                 Example columns         Suggested source /
                                                  format
  ----------------------- ----------------------- -----------------------
  Customers               customer_id,            CSV
                          customer_name, email,   
                          city, created_at        

  Products                product_id,             JSON
                          product_name, category, 
                          price, active           

  Orders                  order_id, customer_id,  MySQL
                          product_id, quantity,   
                          order_amount,           
                          order_status,           
                          order_timestamp         

  Payments                payment_id, order_id,   CSV
                          payment_method,         
                          payment_status,         
                          payment_amount,         
                          payment_timestamp       

  Inventory               product_id,             CSV
                          stock_quantity,         
                          warehouse_id,           
                          updated_at              

  Website events          event_id, user_id,      JSON
                          event_type, product_id, 
                          event_timestamp         
  -----------------------------------------------------------------------

### Relationships

``` text
customers.customer_id  1 ---- many  orders.customer_id
products.product_id    1 ---- many  orders.product_id
orders.order_id        1 ---- many  payments.order_id
products.product_id    1 ---- many  inventory.product_id
```

Define primary keys, foreign keys, data types, nullable fields, and
business rules in a data dictionary before writing transformation jobs.

### Suggested business rules

-   `customer_id`, `product_id`, and `order_id` must not be null.
-   An order must refer to an existing customer and product.
-   Quantity must be a positive integer.
-   Product price and order amount must not be negative.
-   Order status must belong to an agreed list, for example: `PLACED`,
    `SHIPPED`, `DELIVERED`, `CANCELLED`, `RETURNED`.
-   Payment status must belong to an agreed list, for example:
    `SUCCESS`, `FAILED`, `PENDING`, `REFUNDED`.
-   Timestamps should use a consistent timezone, preferably UTC in
    stored data.
-   Duplicate records should be handled using a defined business key,
    not by blindly removing rows that happen to look similar.

## 5. Amazon S3 Data Lake Structure

Create a bucket such as `retail-data-lake-<unique-suffix>`. S3 bucket
names must be globally unique.

Suggested structure:

``` text
s3://retail-data-lake-<unique-suffix>/
|
|-- raw/
|   |-- customers/
|   |-- products/
|   |-- orders/
|   |-- payments/
|   |-- inventory/
|   |-- website-events/
|
|-- processed/
|   |-- customers/
|   |-- products/
|   |-- orders/
|   |-- payments/
|   |-- inventory/
|
|-- analytics/
|   |-- daily-sales/
|   |-- monthly-sales/
|   |-- product-performance/
|   |-- customer-analysis/
|   |-- payment-analysis/
|
|-- rejected/
|   |-- customers/
|   |-- products/
|   |-- orders/
|   |-- payments/
|
|-- scripts/
|
|-- logs/
```

### Data lake layers

-   **Raw / Bronze:** Original source data, retained with minimal
    changes for traceability and replay.
-   **Processed / Silver:** Cleaned, validated, standardized, and
    deduplicated data.
-   **Analytics / Gold:** Business-ready aggregates and joined datasets
    for reporting.

Keep raw data separate from transformed output. Do not overwrite source
files during normal ETL processing.

## 6. Project Modules

### Module 1: Data extraction and ingestion

Build ingestion components for:

-   CSV files.
-   JSON files.
-   MySQL orders table.
-   REST API data (optional extension).
-   SFTP-delivered files (optional extension).

Implement:

-   Source connection configuration.
-   File and record validation.
-   Structured versus semi-structured data handling.
-   Batch ingestion.
-   Incremental extraction using a timestamp or monotonically increasing
    ID.
-   A basic change data capture (CDC) simulation as an advanced
    exercise.
-   Connection pooling where applicable to database extraction.
-   Retry behavior for transient failures.

**Deliverable:** Source data is collected and preserved in the S3 raw
layer.

### Module 2: Data transformation

Use Python for local transformation logic and PySpark in AWS Glue for
distributed ETL.

Implement:

-   Null and invalid-value handling.
-   Duplicate detection using business keys.
-   Type casting and schema enforcement.
-   String and date standardization.
-   Filtering invalid or unwanted records.
-   Derived columns and data enrichment.
-   Aggregations and grouping.
-   Joins between customers, products, orders, and payments.
-   Reconciliation checks between input and output counts.

Example transformation:

Input:

  order_id     customer_id   amount city
  ---------- ------------- -------- -------
  101                    1      500 delhi
  102                    2     null Delhi
  103                    1      500 DELHI

Possible processing:

-   Standardize city values to `Delhi`.
-   Apply an explicit rule for missing amounts; do not silently assume a
    missing amount is zero.
-   Check whether order 103 is a true duplicate before removing it.
-   Send invalid records to the rejected-data area with a reason.

**Deliverable:** Clean, validated datasets are written to the S3
processed layer.

### Module 3: Data loading and file formats

Work with:

-   CSV.
-   JSON.
-   XML (format exercise).
-   Parquet.
-   ORC.
-   Avro.
-   Snappy compression.

Use CSV or JSON for suitable source examples and Parquet for analytical
outputs. Compare file size, schema handling, and query behavior using
representative data.

**Deliverable:** Clean datasets are stored in suitable formats, with
Parquet used for the main analytical outputs.

### Module 4: AWS Glue Data Catalog and Crawlers

Tasks:

1.  Create an AWS Glue database, for example `retail_db`.
2.  Create an IAM role for Glue.
3.  Configure a crawler for the S3 raw or processed data.
4.  Run the crawler.
5.  Inspect the tables and inferred schemas in the Glue Data Catalog.
6.  Review what happens when a schema changes.
7.  Register analytics datasets and partitions as needed.

Understand the difference between the data itself in S3 and the metadata
describing it in the Glue Data Catalog.

**Deliverable:** Tables are discoverable in the Glue Data Catalog and
can be used by Glue jobs and Athena.

### Module 5: AWS Glue ETL jobs with PySpark

Create jobs such as:

  -----------------------------------------------------------------------
  Job                     Input                   Output
  ----------------------- ----------------------- -----------------------
  `clean_customers`       Raw customers           Processed customers

  `clean_products`        Raw products            Processed products

  `clean_orders`          Raw orders              Processed orders

  `join_retail_data`      Customers, products,    Enriched order dataset
                          orders                  

  `sales_aggregation`     Enriched orders         Daily and monthly sales

  `payment_analysis`      Payments and orders     Payment metrics

  `incremental_load`      New source records      Updated processed data
  -----------------------------------------------------------------------

For each job:

-   Define its source and target.
-   Apply transformations.
-   Validate records.
-   Separate rejected records.
-   Log useful metrics.
-   Use parameters for environment-specific paths.
-   Avoid hardcoding credentials.
-   Make reruns safe.

**Deliverable:** Reusable Glue ETL jobs that generate processed and
analytics datasets.

### Module 6: Joins and analytics data model

Join:

``` text
Orders
  order_id
  customer_id
  product_id
  quantity
  order_amount
  order_timestamp

Customers
  customer_id
  customer_name
  city

Products
  product_id
  product_name
  category
```

Create an enriched order dataset containing:

``` text
order_id
customer_id
customer_name
city
product_id
product_name
category
quantity
order_amount
order_status
order_timestamp
```

Study star schema and snowflake schema concepts. As an extension, design
a simple star schema with a fact table for sales and dimensions for
customer, product, and date.

**Deliverable:** A business-friendly dataset that supports reporting
without repeatedly joining raw source files.

### Module 7: Partitioning and performance

Partition large analytics datasets by useful query dimensions, for
example:

``` text
analytics/daily-sales/
  year=2026/
    month=12/
      day=21/
        part-....parquet
```

Tasks:

-   Learn what partitioning is and why it is useful.
-   Choose partition columns based on query patterns and data volume.
-   Use Glue and Athena to inspect partitioned data.
-   Compare queries with and without partition filters.
-   Understand partition pruning.
-   Avoid creating excessive tiny partitions.
-   Compare CSV and Parquet query behavior.
-   Evaluate compression such as Snappy.

**Deliverable:** Partitioned analytical datasets and documented
query-performance comparisons.

### Module 8: Amazon Athena analytics

Use Athena to query the Glue Catalog tables.

Example:

``` sql
SELECT
    city,
    SUM(order_amount) AS total_revenue
FROM enriched_orders
WHERE order_status IN ('SHIPPED', 'DELIVERED')
GROUP BY city
ORDER BY total_revenue DESC;
```

Additional questions:

``` sql
-- Revenue by month
SELECT
    year,
    month,
    SUM(order_amount) AS monthly_revenue
FROM daily_sales
GROUP BY year, month
ORDER BY year, month;

-- Best-selling product categories
SELECT
    category,
    SUM(quantity) AS units_sold
FROM enriched_orders
GROUP BY category
ORDER BY units_sold DESC;

-- Payment failure count
SELECT
    payment_status,
    COUNT(*) AS payment_count
FROM payments
GROUP BY payment_status;
```

Ensure revenue calculations follow a documented rule, such as excluding
cancelled orders and treating refunds consistently.

**Deliverable:** A collection of reusable SQL queries for business
analysis.

### Module 9: IAM and security

Create and understand:

-   IAM users (for human access where needed).
-   IAM roles for AWS services.
-   IAM policies.
-   Trust relationships and trust policies.
-   Least-privilege permissions.
-   S3 access permissions.
-   Glue job and crawler permissions.
-   Athena query and result-bucket permissions.

Security requirements:

-   Do not commit access keys, passwords, or tokens.
-   Do not use broad administrator permissions for routine jobs.
-   Restrict access to only required buckets and prefixes.
-   Use encryption and secure transport.
-   Keep sensitive or personal data out of sample datasets.
-   Use managed secrets or an appropriate secure configuration mechanism
    for database credentials.

**Deliverable:** A documented permission model with separate roles for
the required workloads.

### Module 10: Reliability, monitoring, and production practices

Implement:

-   Input schema validation.
-   Required-field and business-rule checks.
-   Rejected-record output with error reasons.
-   Structured logs.
-   Glue job run monitoring.
-   CloudWatch log and metric inspection.
-   Retry policies for transient errors.
-   Failure notifications as an optional extension.
-   Input/output row-count reconciliation.
-   Idempotent processing so rerunning a job does not create duplicate
    results.
-   A simple audit record containing run ID, start/end time, source,
    output, and status.

**Deliverable:** A pipeline that can be diagnosed, safely rerun, and
monitored.

## 7. Incremental Loading and CDC

Start with a full load, then add incremental processing.

Example approach:

1.  Store the latest successfully processed source timestamp or ID.
2.  Read only records newer than the saved watermark.
3.  Validate and transform the new records.
4.  Write output using a strategy that safely handles reruns and
    updates.
5.  Advance the watermark only after successful completion.
6.  Test duplicate delivery, late-arriving data, and failed runs.

For CDC, first simulate inserts and updates using a source `updated_at`
field. A real database-log-based CDC implementation can be a later
extension.

## 8. Batch versus Streaming

The main project should begin with batch processing because it is easier
to build and debug.

Then add an optional streaming extension:

-   Generate website events continuously.
-   Send events through an appropriate streaming service such as Amazon
    Kinesis.
-   Process the event stream.
-   Store event output in S3.
-   Compare streaming results with the batch pipeline.

This extension demonstrates the difference between batch and streaming;
it is not required for the first working version.

## 9. ETL Tools: What to Implement and What to Study

The main implementation should use AWS Glue and PySpark.

  Tool / concept           Project treatment
  ------------------------ ------------------------------------------------------
  AWS Glue                 Main ETL implementation
  PySpark / Apache Spark   Main transformation engine
  Apache NiFi              Study flow-based ingestion; optional small prototype
  Talend                   Understand ETL workflow concepts
  Pentaho                  Understand ETL workflow concepts
  Airbyte                  Optional alternative for source ingestion
  FTP / SFTP               Optional secure file-ingestion exercise

Do not attempt to build the same complete pipeline in every tool. Focus
on one primary implementation and understand how the alternatives fit
into an ETL architecture.

## 10. Suggested Repository Structure

``` text
retail-data-engineering-platform/
|
|-- datasets/
|   |-- customers/
|   |-- products/
|   |-- orders/
|   |-- payments/
|   |-- inventory/
|   |-- website-events/
|
|-- ingestion/
|   |-- mysql_extractor.py
|   |-- api_extractor.py
|   |-- file_ingestion.py
|   |-- sftp_ingestion.py
|
|-- glue_jobs/
|   |-- clean_customers.py
|   |-- clean_products.py
|   |-- clean_orders.py
|   |-- join_retail_data.py
|   |-- sales_aggregation.py
|   |-- payment_analysis.py
|   |-- incremental_load.py
|
|-- sql/
|   |-- revenue_analysis.sql
|   |-- product_analysis.sql
|   |-- customer_analysis.sql
|   |-- payment_analysis.sql
|
|-- infrastructure/
|   |-- s3/
|   |-- iam/
|   |-- glue/
|
|-- tests/
|   |-- test_data_quality.py
|   |-- test_transformations.py
|
|-- docs/
|   |-- architecture.md
|   |-- data-dictionary.md
|   |-- setup-guide.md
|   |-- decisions.md
|
|-- README.md
|-- .gitignore
```

This is a target structure, not a requirement to create every file on
day one. Add modules as the corresponding phase is implemented.

## 11. Development Roadmap

  -----------------------------------------------------------------------
  Phase                   Work                    Completion criteria
  ----------------------- ----------------------- -----------------------
  1                       Define datasets and     Data dictionary and
                          generate sample data    sample files exist

  2                       Build source extractors Data can be extracted
                                                  from files and MySQL

  3                       Create S3 data lake     Raw data is stored in
                                                  the correct prefixes

  4                       Configure IAM, Glue     Catalog tables are
                          database, and crawler   visible

  5                       Build cleaning ETL jobs Valid and rejected
                                                  records are separated

  6                       Join datasets           Enriched order dataset
                                                  is generated

  7                       Create aggregations     Daily and monthly sales
                                                  outputs exist

  8                       Add Parquet and         Athena can query
                          partitions              partitioned outputs

  9                       Build Athena SQL        Business questions can
                          analysis                be answered

  10                      Add monitoring and      Failures are visible
                          reliability             and jobs can be safely
                                                  rerun

  11                      Add incremental         Only new or changed
                          ingestion               records are processed

  12                      Optional streaming and  Extended architecture
                          dashboard               is demonstrated
  -----------------------------------------------------------------------

## 12. Definition of Done

The first complete version is done when:

-   [ ] Sample customers, products, orders, and payments data exists.
-   [ ] Data can be extracted from at least one file source and one
    database source.
-   [ ] Original data is preserved in S3 raw storage.
-   [ ] A Glue database and crawler create catalog tables.
-   [ ] Glue ETL jobs clean and validate the datasets.
-   [ ] Invalid records are written to a rejected area with reasons.
-   [ ] Orders are joined with customer and product data.
-   [ ] Daily or monthly sales aggregations are generated.
-   [ ] Analytics outputs are stored in Parquet.
-   [ ] At least one analytics dataset is partitioned.
-   [ ] Athena can query the resulting datasets.
-   [ ] IAM permissions follow least privilege.
-   [ ] Job logs and failure information can be inspected.
-   [ ] A job can be rerun without creating duplicate results.
-   [ ] Architecture, data dictionary, setup, and sample queries are
    documented.

## 13. Important Concepts Checklist

Use this list to track learning while building the project.

### ETL fundamentals

-   [ ] Extract, Transform, Load
-   [ ] ETL versus ELT
-   [ ] ETL architecture and use cases
-   [ ] Data sources and connections
-   [ ] Structured, semi-structured, and unstructured data

### Transformation and integration

-   [ ] Data cleaning and enrichment
-   [ ] Normalization and standardization
-   [ ] Filtering and aggregation
-   [ ] Joins and schema changes
-   [ ] Incremental loading and CDC
-   [ ] Batch versus streaming
-   [ ] Data reliability and accuracy
-   [ ] Data validation and integrity

### Tools and formats

-   [ ] AWS Glue and PySpark
-   [ ] Apache NiFi concepts
-   [ ] Talend and Pentaho concepts
-   [ ] CSV and JSON
-   [ ] XML
-   [ ] Parquet, ORC, and Avro
-   [ ] Snappy compression
-   [ ] FTP versus SFTP

### AWS and analytics

-   [ ] Amazon S3 and data lake
-   [ ] Landing, Bronze, Silver, and Gold layers
-   [ ] Glue Data Catalog
-   [ ] Glue Crawlers
-   [ ] Glue ETL jobs
-   [ ] IAM users, roles, policies, and trust policies
-   [ ] Amazon Athena
-   [ ] Optional Redshift integration

### Production practices

-   [ ] Partitioning and partition pruning
-   [ ] Error handling and rejected records
-   [ ] Logging and monitoring
-   [ ] Least-privilege security
-   [ ] Idempotent ETL jobs
-   [ ] Incremental processing and safe reruns

## 14. Cost and AWS Account Safety

This project uses billable AWS services. Before deploying:

-   Check current AWS pricing for S3, Glue, Athena, CloudWatch, and any
    optional services.
-   Use small sample datasets and short Glue job runs while learning.
-   Avoid leaving development resources running unnecessarily.
-   Configure an AWS Budget and billing alerts.
-   Review Athena query output locations and scanned-data costs.
-   Delete test resources and data when no longer needed.
-   Never assume that a service is free simply because the project is
    educational.

Do not upload real customer information. Use synthetic data for the
portfolio project.

## 15. Portfolio Presentation

Your GitHub README should include:

1.  Problem statement and business scenario.
2.  Architecture diagram.
3.  Technologies used.
4.  Dataset descriptions and relationships.
5.  S3 folder structure.
6.  Glue crawler and Data Catalog explanation.
7.  ETL transformation examples.
8.  Data-quality and rejected-record strategy.
9.  Athena SQL examples and sample results.
10. Performance and partitioning comparison.
11. Security and IAM design.
12. Setup instructions and cost warnings.
13. Screenshots of successful jobs and query results (without exposing
    account IDs, credentials, or personal data).

### Suggested project summary for a CV

> Designed and implemented an AWS-based retail data engineering platform
> using Amazon S3, AWS Glue, PySpark, Glue Data Catalog, and Amazon
> Athena. Built ingestion and ETL workflows to clean, validate, join,
> and aggregate multi-source retail data; organized analytics outputs in
> partitioned Parquet datasets; and applied IAM least-privilege access,
> monitoring, and data-quality checks.

Only claim the features you have actually implemented and tested.

------------------------------------------------------------------------

## Recommended Build Order

Start with a small, working pipeline:

**CSV / MySQL → S3 Raw → Glue Crawler → Glue PySpark Job → S3 Processed
(Parquet) → Athena Query**

Once this works end to end, add more sources, joins, partitions,
incremental loads, monitoring, and optional streaming. This keeps the
project manageable while progressively covering the course concepts.
