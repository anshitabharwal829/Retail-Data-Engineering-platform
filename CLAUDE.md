# Retail Data Engineering & Analytics Platform

**Rule: always follow `docs/PLAN.md`; tick completed items there.**

## Goal
AWS data platform for a fictional e-commerce retailer: ingest multi-source data, keep raw copies in S3, clean/validate/join with Glue + PySpark, write Parquet, query with Athena. Synthetic data only; no credentials in the repo; Phase 1 is local-only (no AWS).

## S3 layout (`s3://retail-data-lake-<suffix>/`)
`raw/` (bronze, untouched source) · `processed/` (silver, cleaned) · `analytics/` (gold, partitioned Parquet) · `rejected/` (invalid records + reason) · plus `scripts/`, `logs/`.

## Six datasets
customers (CSV) · products (JSON) · orders (MySQL) · payments (CSV) · inventory (CSV) · website events (JSON).
Keys: orders→customers/products, payments→orders, inventory→products.

## Repo structure
datasets/ · ingestion/ · glue_jobs/ · sql/ · infrastructure/{s3,iam,glue}/ · tests/ · docs/ · README.md · .gitignore

## Phases
Phase list is being replaced with the 10 phases (0-9) from the corrected plan, once the user re-supplies it (see status below).

## Status
- Phase 1 code written (generator, extractors, tests, docs). 20 tests pass.
- docs/PLAN.md still holds the OLD plan: the corrected file was not attached to the last message.
- Extra (not in the supplied plan): Flask storefront `webshop/`, analytics API `backend/` (FastAPI) and React+Vite dashboard `frontend/`, all served on ONE port (8013) by `./run.sh`: `/` home, `/dashboard` analytics, `/how-it-works`, `/store/` shop, `/docs` Swagger, `/api/*`. Backend is Python, frontend is React (user requirement).
