# RetailHub

A full-stack e-commerce site that will later feed a data engineering pipeline.
Everything runs locally and is free. All data is synthetic.

**Current phase: A2 (product catalogue and search).**

## Setup

You need Docker with Docker Compose.

```bash
cd retailhub
cp .env.example .env      # then change the two passwords
docker compose up --build
```

| What | Where |
| --- | --- |
| Website | http://localhost:5173 |
| API docs (Swagger) | http://localhost:8000/docs |
| Health / readiness | http://localhost:8000/api/v1/health, `/api/v1/ready` |
| MySQL | `127.0.0.1:3307` |
| Redis | `127.0.0.1:6380` |
| Meilisearch | http://localhost:7700 (search engine, key `MEILI_MASTER_KEY`) |

If a port is already in use, change it in `.env`.

## Load the catalogue

```bash
docker compose exec backend python -m commands.seed_catalog
```

This loads 31 categories and 62 products (166 variants) from `seed/`, creates the
dev accounts below, and builds the search index. Running it again adds only what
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

Forgot-password is a mock: the reset link is written to the backend log
(`docker compose logs backend`) instead of being emailed.

## Common commands

```bash
docker compose exec backend pytest -p no:cacheprovider   # backend tests
docker compose exec frontend npm test                    # frontend tests
docker compose exec backend alembic upgrade head         # apply migrations (also runs on start)
docker compose exec backend alembic check                # models and migrations agree?
docker compose down                                      # stop (data is kept)
docker compose down -v                                   # stop and delete the database
```

After changing `frontend/package.json` or `frontend/vite.config.ts`, run
`docker compose up -d --build frontend`.

See [docs/DATABASE.md](docs/DATABASE.md) for the tables and the price and stock rules.

Tests use their own database (`retailhub_test`), Redis database 15 and search index `products_test`, so they
never touch your development data. That database is created the first time
MySQL starts with an empty volume.

MySQL only reads the passwords the first time it creates its data volume.
If you change them later, run `docker compose down -v` first.
