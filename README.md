# Retail Data Engineering Platform

Portfolio data-engineering project (AWS Glue / PySpark / Athena). Plan: [docs/PLAN.md](docs/PLAN.md).
Phase 1 (current): synthetic data generator and local extractors (MySQL, REST API, files, SFTP). No AWS used.
A Flask storefront (`python -m webshop.app`) produces live orders, payments and web events as extra source data.

## Quick start
```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env
python -m datasets.generate_data
pytest -q
```
Full steps (MySQL, API, SFTP): [docs/setup-guide.md](docs/setup-guide.md). Data model: [docs/data-dictionary.md](docs/data-dictionary.md).
All data is fictional. Never commit `.env`.

## Dashboard (Python backend + React frontend)
- `backend/` is a FastAPI service that computes the dashboard numbers from the generated datasets (revenue rules in `backend/analytics.py`).
- `frontend/` is a React + TypeScript (Vite) app that calls it.
```bash
python -m datasets.generate_data                    # once
./run.sh                                            # builds the UI if needed, serves everything on ONE port
```
Open **http://localhost:8013** (`SITE_PORT=9000 ./run.sh` to change it):
`/` home · `/dashboard` analytics · `/how-it-works` · `/store/` storefront · `/docs` Swagger · `/api/*` API.
Frontend development with hot reload (optional): `cd frontend && npm run dev` (port 5173, proxies to 8013).
