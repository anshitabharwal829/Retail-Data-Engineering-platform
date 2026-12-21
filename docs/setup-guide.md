# Setup guide (Phase 1, local only — no AWS)

## 1. Environment
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # then edit the passwords; .env is git-ignored
```

## 2. Generate data
```bash
python -m datasets.generate_data --customers 1000 --products 200 --orders 5000 --dirty-rate 0.05 --seed 42
```
Writes CSV/JSON files under `datasets/<name>/` and `datasets/mysql_seed.sql`. Same seed = same data.

## 3. File ingestion report
```bash
python -m ingestion.file_ingestion datasets/customers/customers.csv datasets/products/products.json datasets/website-events/events.jsonl
```

## 4. REST API extraction (mock server)
```bash
uvicorn ingestion.mock_api:app --port 8012 &           # set MOCK_API_FAIL_EVERY=3 to inject 503s
python -m ingestion.api_extractor                       # -> data_out/products_api.json
```
If port 8012 is taken, change the port and `API_BASE_URL` in `.env`.

## 5. MySQL (requires Docker)
```bash
docker compose up -d mysql
python -m datasets.generate_data --load-mysql           # loads orders into MySQL
python -m ingestion.mysql_extractor                     # -> datasets/orders/orders.csv
```

## 6. SFTP exercise (requires Docker)
```bash
docker compose up -d sftp
python -m ingestion.sftp_ingestion                      # uploads customers.csv, downloads to data_out/sftp/
```

## 7. Tests
```bash
pytest -q
```
Tests use mocks for MySQL and SFTP and a real in-process mock API.

## Cleanup
`docker compose down -v`

## 8. Storefront (live data source)
```bash
python -m datasets.generate_data     # catalog + stock come from the generated files
python -m webshop.app                # standalone: http://127.0.0.1:8011 (the full site serves it at /store/, see section 9)
```
Browse, search, filter, add to cart and check out (payment is simulated; ~10% fail). Each checkout writes:
- `orders` (one row per cart line, IDs from 1,000,001), `customers_web`, `payments_web` into SQLite (`data_out/webshop.db`), or MySQL with `STORE_BACKEND=mysql` (same DB as section 5; then `ingestion.mysql_extractor` picks the web orders up too).
- `datasets/website-events/live_events.jsonl`: page_view, search, add_to_cart, remove_from_cart, purchase events.

## 9. Analytics dashboard (Python API + React)
```bash
python -m datasets.generate_data --years 3 --start-year 2024   # data must span several years
./run.sh                                                       # ONE port: http://localhost:8013
```
Everything is served by the FastAPI app on that port: `/` React home page, `/dashboard` analytics, `/how-it-works` (React, built into `frontend/dist`), `/store/` Flask storefront, `/docs` Swagger, `/api/*` analytics API. `run.sh` rebuilds the frontend when its sources change. Hot-reload development: `cd frontend && npm run dev` (port 5173, proxies to 8013; set `VITE_BACKEND_URL` if the site runs elsewhere). If the backend is stopped, every card shows an error with a Retry button.

Revenue rules used by the dashboard: orders with status PLACED/SHIPPED/DELIVERED only; the first row per `order_id` is kept; rows with a bad timestamp, NULL/negative amount, non-positive quantity or an unknown customer/product are dropped and counted in the API's `quality` field. Customer segments are by lifetime spend (top 15% High-Value, next 35% Mid-Value, rest Low-Value).

Ports: the whole site 8013 (SITE_PORT). Only the mock products API (8012) and the optional dev server (5173) are separate.
