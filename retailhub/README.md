# RetailHub

A full-stack e-commerce site that will later feed a data engineering pipeline.
Everything runs locally and is free. All data is synthetic.

**Status:** complete. The website (phases A0–A8) and the data platform (phases B1–B12) are done: extraction,
a Bronze/Silver/Gold lake on Parquet, PySpark cleaning and joins, a star schema, aggregates, DuckDB SQL,
quality checks and monitoring, incremental loads, and an admin dashboard that reads the lake.

- [Setup](#setup)
- [Architecture](#architecture)
- [The whole project, end to end](#the-whole-project-end-to-end)
- [Testing and CI](#testing-and-ci)
- [Technologies](#technologies)
- [What I learned](#what-i-learned)
- [Screenshots](#screenshots)
- Reference: [docs/DATABASE.md](docs/DATABASE.md) (tables and rules), [docs/SIMULATOR.md](docs/SIMULATOR.md) (traffic simulator), [docs/architecture.md](docs/architecture.md) (data platform design)

## Setup

You need Docker with Docker Compose. Node.js 20+ is only needed to run the end-to-end test.

```bash
cd retailhub
cp .env.example .env                 # 1. set the passwords and secrets (each line says how)
docker compose up --build -d         # 2. MySQL, Redis, Meilisearch, API and website; migrations run on start
docker compose exec backend python -m commands.seed_catalog          # 3. dev accounts, catalogue, search index
docker compose exec backend python -m commands.simulate_traffic \    # 4. optional: 90 days of history (about an hour)
  --days 90 --users 500 --orders-per-day 50-200
```

Then open http://localhost:5173 and log in as `admin@example.com` (password: `SEED_PASSWORD` from `.env`).

| What | Where |
| --- | --- |
| Website | http://localhost:5173 |
| API docs (Swagger) | http://localhost:8000/docs |
| Health / readiness | http://localhost:8000/api/v1/health, `/api/v1/ready` |
| MySQL | `127.0.0.1:3307` |
| Redis | `127.0.0.1:6380` |
| Meilisearch | http://localhost:7700 (search engine, key `MEILI_MASTER_KEY`) |

If a port is already in use, change it in `.env`.

## Architecture

```
 Browser ──► Vite dev server :5173 ──/api──► FastAPI :8000 ──► MySQL 8.4      (source of truth)
             React 18 + TypeScript           │   │          ├─► Redis        (refresh tokens, rate limits)
             (single-page app)               │   │          └─► Meilisearch  (product search, ids only)
                                             │   └─ background task: marks idle carts abandoned every minute
                                             └─ commands/: seed_users, seed_catalog, reindex_search, simulate_traffic
```

| Layer | Stack | Where |
| --- | --- | --- |
| Website | React 18, TypeScript, Vite, Tailwind CSS v4, React Router 7, TanStack Query (server data), Zustand (auth, toasts), Zod (form checks), Recharts (admin charts, loaded only on admin pages) | `frontend/src/` |
| API | FastAPI, Pydantic v2, SQLAlchemy 2 (async, aiomysql), Alembic migrations, JWT access tokens + rotating refresh cookies, bcrypt | `backend/app/` |
| Business rules | One module per area: carts, quote, orders, order_flow, payments (mock), inventory, pricing, reviews, wishlist, notifications, tracking, analytics | `backend/app/services/` |
| Data | MySQL (DECIMAL money, UTC timestamps, soft deletes, every change logged); Redis; Meilisearch | `docs/DATABASE.md` |
| Scripts | Seed data, search reindex, traffic simulator | `backend/commands/`, `seed/` |

How a request flows: a page calls the API through TanStack Query (`frontend/src/api/`). A router in
`backend/app/routers/` checks the input with Pydantic and the user's role, then calls a service, which
does the work in one database transaction. Services are the only code that changes stock
(`inventory.adjust_stock`), order status (`orders.set_status`, `order_flow.change_status`) or money.

**Safety nets:**
- **Error boundaries** keep the header and navigation working if one page crashes.
- **Rate limits** (Redis) protect login, sign-up, password reset and checkout:

  | Endpoint | Limit |
  | --- | --- |
  | Login | 10 failed tries per email and 30 tries per IP, per 15 minutes |
  | Sign-up | 5 per IP per hour |
  | Checkout | 10 orders per minute |

  Over the limit the API answers `429 Too Many Requests` with `Retry-After`.
- **Order placement** is idempotent: a double click cannot create a second order.

## Load the catalogue

```bash
docker compose exec backend python -m commands.seed_catalog
```

This loads 31 categories, 62 products (166 variants) and 6 coupons from `seed/`,
creates the dev accounts below (the customer gets ₹5,000 of mock wallet money),
and builds the search index. Running it again adds only what
is missing. Brands and products are made up. To change the seed files, edit and run
`python seed/generate.py seed` (same output every time).

If search results look out of date, rebuild the index from MySQL:

```bash
docker compose exec backend python -m commands.reindex_search
```

## Development accounts

```bash
docker compose exec backend python -m commands.seed_users
```

This creates `admin@example.com`, `seller@example.com` and `customer@example.com`,
all with the `SEED_PASSWORD` from your `.env`. New sign-ups are always customers.

### Trying checkout

All payments are mock. Nothing real is charged.

| Method | What happens |
| --- | --- |
| Cash on delivery | Order confirmed, payment pending |
| UPI | Approved after a 2-second wait |
| Card `4111 1111 1111 1111` | Approved |
| Card `4000 0000 0000 0002` | Declined: the order is cancelled and the items go back to your cart |
| Wallet | Paid from the balance, if it is enough |

Coupons to try: `WELCOME10` (10%, once per customer), `FLAT100` (over ₹999),
`BOOKS20` (books only), `FIRST50` (first 50 orders), `MONSOON15` (expired) and
`DIWALI25` (not started yet).

### Managing orders

Log in as `admin@example.com` and open http://localhost:5173/admin/orders to filter
orders, move them through processing, shipped and delivered (one at a time or in
bulk), cancel them and handle returns. Customers see their orders under
**My orders** (`/account/orders`), where they can cancel before shipping and ask
for a return within 7 days of delivery. The allowed moves are listed in
[docs/DATABASE.md](docs/DATABASE.md).

### Reviews, wishlist and notifications

- **Reviews:** only customers whose order was delivered can review a product. Try it
  as `customer@example.com` on *The Monsoon Letters* (delivered in the dev data).
  The product page shows the average, a 5★–1★ chart (click a bar to filter) and
  "Helpful" votes. Product cards show stars once a product has reviews, and lists
  can be sorted by **Top rated** or filtered to 4★ & up.
- **Wishlist:** the heart on a product page, **Save for later** in the cart, and
  `/account/wishlist` with **Move to cart**.
- **Notifications:** the bell in the header (checked every 30 seconds) lists order
  updates and back-in-stock alerts; `/account/notifications` has the full list.
  Move an order through the admin pages to see them arrive.

### Admin panel

Log in as `admin@example.com` and open http://localhost:5173/admin.

| Page | What it does |
| --- | --- |
| Dashboard | Today's orders, revenue, new customers and cart conversion against yesterday; 30-day revenue line; top products; orders by status; low stock; recent orders |
| Products | Search and filter; create and edit products with variants and images; restock or correct stock (logged in `inventory_logs`); CSV export and import (check the file first, then import; all or nothing) |
| Customers | Search, sort by spend or orders; detail page with orders, reviews and an activity timeline; deactivate (signs them out everywhere) or reactivate |
| Coupons | Create and edit (codes are never deleted, switch them off); uses, discount given and revenue per coupon |
| Analytics | For any IST date range up to a year: sales by day, category and payment method, top products, customer cohorts, cart outcomes (including recovered carts), coupons, and search: top queries, searches with no results, click-through and search-to-purchase |
| Reports | Download any table as CSV, optionally for a date range on `created_at` or `updated_at` (password hashes are never exported) |
| Data platform | The data lake's Gold layer, read with DuckDB (phase B12): total revenue, orders, average order value and payment success, revenue per day or month, top products and customers, payment methods, stock alerts, and the last pipeline run. As of the last run, not live |
| Pipeline | The last 10 pipeline runs from the audit trail, each with its stages, and rejected rows by rule |

Revenue everywhere leaves out cancelled and refunded orders. A cart is marked
abandoned after 30 minutes without a change (a background task in the API checks
every minute).

### Traffic simulator

The storefront records every page view and search (see
[docs/DATABASE.md](docs/DATABASE.md#event-tracking-phase-a7)). To fill the shop with
three months of realistic, deliberately messy history, run:

```bash
docker compose exec backend python -m commands.simulate_traffic --days 90 --users 500 --orders-per-day 50-200
```

It takes about an hour at these sizes and runs once per database (`--force` adds another run).
Every simulated shopper can log in with `SEED_PASSWORD`. A legacy order CSV with mixed
date formats is written to `backend/exports/`. What it creates, and the mess it adds on
purpose, is described in [docs/SIMULATOR.md](docs/SIMULATOR.md).

### Pipeline source files (phase B1)

The data platform reads six files exported from the database. Columns, keys and business rules
(R01–R11) are in [docs/data-dictionary.md](docs/data-dictionary.md).

```bash
docker compose exec backend python -m scripts.export_data                    # data/exports/: 6 files, then a consistency check
docker compose exec backend python -m scripts.generate_dirty_data --dirty-rate 0.05 --seed 42   # data/dirty/ + answer_key.json
docker compose exec backend python -m scripts.verify_exports --input-dir /data/dirty           # see what the dirty files break
```

`data/` is on your machine (mounted at `/data` in the backend) and git ignores it. The export
takes about 2 minutes; `events.jsonl` is about 450 MB.

### Data pipeline (phase B2 onwards)

The pipeline lives in [`data-platform/`](data-platform/README.md) and runs in its own container,
which `docker compose up` does not start:

```bash
docker compose run --rm pipeline python -m pipeline.ingestion.file_ingestion                  # files → data/lake/raw/
docker compose run --rm pipeline python -m pipeline.ingestion.mysql_extractor --incremental   # MySQL → data/lake/raw/
docker compose run --rm pipeline python -m pipeline.catalog.validate                          # raw vs the schema catalog
docker compose run --rm pipeline python -m pipeline.cleaning                                  # raw → processed/ + rejected/ (PySpark)
docker compose run --rm pipeline python -m pipeline.transformation                            # processed/ → analytics/: joins, star schema
docker compose run --rm pipeline python -m pipeline.aggregation                               # analytics/: sales, payments, inventory
docker compose run --rm pipeline python -m pipeline --all                                     # clean → join → aggregate, with checks
docker compose run --rm pipeline python -m pipeline --all --mode incremental                  # only what changed (watermarks)
docker compose run --rm pipeline python -m pipeline.query                                     # SQL shell (DuckDB) over the lake
```

The lake's layers and rules are described in [`docs/architecture.md`](docs/architecture.md); formats, partitioning and the benchmark in [`docs/performance.md`](docs/performance.md).

It reads MySQL as `pipeline_reader`, a user that can only `SELECT`. New databases create it from
`PIPELINE_DB_PASSWORD` in `.env`; on an existing one, run
`docker compose exec mysql bash /docker-entrypoint-initdb.d/02-pipeline-reader.sh` once.

Forgot-password is a mock: the reset link is written to the backend log
(`docker compose logs backend`) instead of being emailed.

## The whole project, end to end

From an empty machine to the dashboard, everything local and free:

```bash
cd retailhub
cp .env.example .env                                   # set the passwords (PIPELINE_DB_PASSWORD too)
docker compose up --build -d                           # MySQL, Redis, Meilisearch, API, website
docker compose exec backend python -m commands.seed_catalog                   # accounts, catalogue, search index
docker compose exec backend python -m commands.simulate_traffic --days 90 --users 500 --orders-per-day 50-200   # ~1 hour
docker compose build pipeline                          # the PySpark + DuckDB image
docker compose run --rm pipeline python -m pipeline --all --mode auto --source mysql   # MySQL → raw → processed → analytics, checks
docker compose run --rm -T pipeline python -m pipeline.query --file sql/revenue_analysis.sql             # SQL over the lake
```

Then log in as `admin@example.com` and open http://localhost:5173/admin/data-platform. Every
later run of the same pipeline command is incremental: it lands and processes only what changed.

```
 Website → MySQL → Extractor (read-only, watermark) → Raw (Bronze) → Cleaning (PySpark) → Processed (Silver, Parquet)
   → Joins + star schema → Analytics (Gold, partitioned Parquet) → DuckDB → FastAPI /api/v1/analytics → Admin dashboard
```

The design of each step is in [`docs/architecture.md`](docs/architecture.md); the pipeline's commands in
[`data-platform/README.md`](data-platform/README.md).

## Testing and CI

| What | Command |
| --- | --- |
| Backend tests + coverage (fails under 70%) | `docker compose exec -e COVERAGE_FILE=/tmp/.coverage backend pytest -p no:cacheprovider --cov` |
| Backend lint and types | `docker compose exec backend ruff check .` and `docker compose exec backend mypy` |
| Frontend unit tests (Vitest) | `docker compose exec frontend npm test` |
| Frontend lint and types | `docker compose exec frontend npm run lint` and `docker compose exec frontend npm run typecheck` |
| End-to-end (Playwright, against the running stack) | `cd frontend && npm ci && npx playwright install chromium && npm run e2e` |

- **Backend tests** cover over 80% of `app/` and `commands/`.
- **The end-to-end test** signs up a new shopper, browses, adds a product to the cart, checks out with
  cash on delivery and finds the order in the order history. It runs at desktop (1440px) and phone
  (390px) sizes. To use a Chrome you already have instead of downloading one, set
  `CHROME_PATH=/usr/bin/google-chrome`.
- **CI:** `.github/workflows/retailhub-ci.yml` (at the repository root) runs on every push and pull
  request that touches `retailhub/`. It has three jobs:
  - Ruff and mypy;
  - ESLint, type check, Vitest and a production build;
  - starts the Docker stack, runs the backend tests with coverage, seeds it and runs the Playwright test.

  Secrets in CI are random throwaway values.

## Common commands

```bash
docker compose exec backend alembic upgrade head         # apply migrations (also runs on start)
docker compose exec backend alembic check                # models and migrations agree?
docker compose down                                      # stop (data is kept)
docker compose down -v                                   # stop and delete the database
```

After changing `frontend/package.json` or `frontend/vite.config.ts`, run
`docker compose up -d --build frontend`. After changing `backend/requirements*.txt`, run
`docker compose up -d --build backend`.

See [docs/DATABASE.md](docs/DATABASE.md) for the tables and the price and stock rules, and
[docs/SECURITY.md](docs/SECURITY.md) for the security headers and the latest dependency audit.

Tests use their own database (`retailhub_test`), Redis database 15 and search index `products_test`, so they
never touch your development data. That database is created the first time
MySQL starts with an empty volume.

MySQL only reads the passwords the first time it creates its data volume.
If you change them later, run `docker compose down -v` first.

## Look and feel

- **Colours:** deep indigo (`brand-*`) for primary actions, warm amber (`accent`) for highlights and "Buy now",
  coral (`sale`) for discounts. All tokens live in `frontend/src/index.css` under `@theme`.
- **Type:** Inter, bundled locally with `@fontsource-variable/inter` (no Google Fonts request).
- **Icons:** `lucide-react`.
- **Building blocks** in `frontend/src/components/ui/`: Button (default, accent, outline, ghost, soft, danger),
  Badge, Skeleton, QuantityStepper, StarRating (renders only when real reviews exist), Toaster.
- If you add a frontend package, rebuild the container so its own `node_modules` gets it:
  `docker compose up -d --build frontend`.

## Technologies

| Area | Used |
| --- | --- |
| Website | React 18, TypeScript, Vite, Tailwind CSS v4, React Router 7, TanStack Query, Zustand, Zod, Recharts, lucide-react, Vitest, Testing Library, Playwright |
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), aiomysql, Alembic, PyJWT, bcrypt, DuckDB (reads the lake) |
| Data stores | MySQL 8.4, Redis 8, Meilisearch |
| Data platform | PySpark 3.5 (Java 17), Parquet (Snappy), Hive-style partitions, DuckDB, pandas, PyYAML schema catalog, ORC and Avro (benchmark only) |
| Quality and operations | Custom data quality checks, structured JSON logs, audit trail, retry, watermarks, idempotent writes (stage → count → swap) |
| Tooling | Docker Compose, GitHub Actions, ruff, mypy, ESLint, pytest |

All of it is open source and runs on one machine; no cloud account or paid service is needed.

## What I learned

- **Keep the raw data.** Landing every batch unchanged (Bronze) meant a bug in cleaning was never
  a lost day: fix the rule, run again from raw/.
- **Reconcile everything.** input = valid + rejected + duplicates, checked from the files written,
  caught real bugs that "the job finished" would have hidden. A number is only right if two
  independent paths agree on it (Spark's aggregates and DuckDB's SQL, to the paisa).
- **One definition of revenue.** Writing R14 once and applying it everywhere stopped four
  reports from disagreeing about the same month.
- **Idempotency makes failure cheap.** Staging, counting back and swapping in, plus a merge on the
  business key, mean any run can be repeated, so retries, `--from` and incremental reruns are safe.
- **Move the watermark last.** An incremental load is only safe if the watermark moves after the
  whole run succeeds; otherwise a failure silently skips data.
- **Columnar formats and partitions matter.** 455 MB of JSON lines became 30 MB of Parquet, and a
  month filter opens one file in four. On S3 and Athena that is cost, not just speed.
- **The lake can be the warehouse.** DuckDB reads the Gold Parquet in-process, so the dashboard
  needed no second database and no load step.
- **Polling CDC is simple but has edges:** it misses deletes and trusts `updated_at`; log-based CDC
  (Debezium on the binlog) is the next step when that matters.

## Screenshots

_To add:_ `docs/screenshots/` — the shop's home page, a product page, checkout, the admin
dashboard, **Data platform** (`/admin/data-platform`) and **Pipeline** (`/admin/pipeline`).
Take them after `python -m pipeline --all` so the data-platform pages have data.
