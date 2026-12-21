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
uvicorn backend.main:app --port 8013                # terminal 1
cd frontend && npm install && npm run dev           # terminal 2 -> http://localhost:5173
```
