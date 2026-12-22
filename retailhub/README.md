# RetailHub

A full-stack e-commerce site that will later feed a data engineering pipeline.
Everything runs locally and is free. All data is synthetic.

**Current phase: A5 (reviews, wishlist, notifications).**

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

## Look and feel

- **Colours:** deep indigo (`brand-*`) for primary actions, warm amber (`accent`) for highlights and "Buy now",
  coral (`sale`) for discounts. All tokens live in `frontend/src/index.css` under `@theme`.
- **Type:** Inter, bundled locally with `@fontsource-variable/inter` (no Google Fonts request).
- **Icons:** `lucide-react`.
- **Building blocks** in `frontend/src/components/ui/`: Button (default, accent, outline, ghost, soft, danger),
  Badge, Skeleton, QuantityStepper, StarRating (renders only when real reviews exist), Toaster.
- If you add a frontend package, rebuild the container so its own `node_modules` gets it:
  `docker compose up -d --build frontend`.
