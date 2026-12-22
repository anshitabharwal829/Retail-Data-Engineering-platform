# RetailHub database

MySQL 8, managed with Alembic migrations in `backend/alembic/versions/`.
This file grows with each phase.

## Rules every table follows

- **Timestamps are UTC**, stored as `DATETIME(6)`. The site shows them in IST.
- **`created_at` and `updated_at` are set by MySQL**, so they are correct even
  after a raw SQL update. `updated_at` is indexed for incremental extracts.
  Append-only tables (`inventory_logs`) have only `created_at`.
- **Rows are never deleted.** Hide them with `is_active = false`.
- **Money is `DECIMAL(10,2)`** and `Decimal` in Python, never a float. The API
  sends prices as strings (`"1299.00"`).

## Tables so far

| Table | Purpose |
| --- | --- |
| `users` | Accounts. `role` is `customer`, `seller` or `admin`. Sign-ups are always customers. |
| `categories` | Two-level tree through `parent_id` (for example Electronics > Audio). |
| `products` | One row per product. Belongs to a category and a seller. |
| `product_images` | One to three pictures per product. One has `is_primary = true`. |
| `product_variants` | What is actually bought, such as "Blue / 256 GB". Holds the stock. |
| `inventory_logs` | Every stock movement, with the quantity before and after. |

## Price rule

- A variant's **regular price** is its `price_override`, or else the product's `base_price`.
- A **sale runs** when `sale_price` is set and the time is inside
  `[sale_start, sale_end)`. A missing start or end means no limit on that side.
- During a sale, every variant gets the **same percentage off** as the product
  (`sale_price / base_price`), rounded to the paisa.
- Lists filter and sort on the product-level price. A variant with an override
  may cost more than that "from" price.

The code is in `backend/app/services/pricing.py`.

## Stock rule

Stock changes only through `services.inventory.adjust_stock`. It locks the variant
row (`SELECT ... FOR UPDATE`), updates `stock_quantity` and writes an
`inventory_logs` row in the same transaction. A `CHECK` constraint stops
`stock_quantity` from ever going below zero, even through raw SQL.

So for every variant, `stock_quantity` equals the sum of its
`inventory_logs.quantity_change`. That is a useful data-quality check later.

## Search

Meilisearch holds a copy of active products for ranking and typo tolerance.
It returns ids only. Prices and stock always come from MySQL. Rebuild it with
`python -m commands.reindex_search`. A rebuild swaps in a new index, so search
keeps working while it runs.
