# RetailHub

A full-stack e-commerce site that will later feed a data engineering pipeline.
Everything runs locally and is free. All data is synthetic.

**Current phase: A0 (project skeleton).**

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

If a port is already in use, change it in `.env`.

## Common commands

```bash
docker compose exec backend pytest -p no:cacheprovider   # backend tests
docker compose exec backend alembic upgrade head         # apply migrations (also runs on start)
docker compose exec backend alembic check                # models and migrations agree?
docker compose down                                      # stop (data is kept)
docker compose down -v                                   # stop and delete the database
```

After changing `frontend/package.json`, run `docker compose up --build -V`
so the container's `node_modules` is rebuilt.

MySQL only reads the passwords the first time it creates its data volume.
If you change them later, run `docker compose down -v` first.
