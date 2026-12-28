# Data dictionary: pipeline source files (phase B1)

The data platform (phase B) reads six source files exported from the shop's MySQL database. This
file describes them, and the business rules (R01–R11) that the cleaning jobs check. A rejected
row carries the rule ID in its `reject_reason`.

The same columns, types, keys and allowed values are in machine-readable form in the schema
catalog, [`data-platform/pipeline/catalog/schemas.yaml`](../data-platform/pipeline/catalog/schemas.yaml),
which the pipeline reads (see [architecture.md](architecture.md#the-catalog-and-the-data)). When
a column changes, update both.

```bash
docker compose exec backend python -m scripts.export_data          # writes retailhub/data/exports/, then checks it
docker compose exec backend python -m scripts.generate_dirty_data  # writes retailhub/data/dirty/ + answer_key.json
docker compose exec backend python -m scripts.verify_exports [--input-dir /data/dirty]
```

| Dataset | File | Format | Grain / business key | Source tables |
| --- | --- | --- | --- | --- |
| Customers | `customers.csv` | CSV | one customer: `customer_id` | `users` (role `customer`) + their main address |
| Products | `products.json` | JSON array | one product: `product_id` | `products`, `categories`, `product_variants` |
| Orders | `orders.csv` | CSV | **one order line**: `order_id` + `line_no` | `orders` + `order_items` + `product_variants` + `addresses` |
| Payments | `payments.csv` | CSV | one payment: `payment_id` | `orders` (payment fields) |
| Inventory | `inventory.csv` | CSV | one variant in one warehouse: `variant_id` + `warehouse_id` | `product_variants` |
| Website events | `events.jsonl` | JSON lines | one event: `event_id` | `page_views` + `search_logs` |

**Conventions in every file**

- **Timestamps:** ISO 8601 in UTC with microseconds and a `Z`: `2026-12-22T10:17:06.971769Z` (R07). The site shows IST (UTC+05:30); the files never do.
- **Money:** rupees (₹) as a plain number with two decimals (`1299.00`; JSON numbers such as `1299.0`). No currency symbol in the data.
- **NULL:** an empty field in CSV, `null` in JSON.
- **Booleans:** `1`/`0` in CSV, `true`/`false` in JSON.
- **`updated_at`** changes whenever the row, or a row it is built from, changes. Phase B2 uses it as the watermark for incremental extracts.
- **Encoding:** UTF-8. Header row in every CSV.

## Why these shapes

- **Orders at line grain.** The pipeline aggregates by order, product, customer and day. A line is the smallest unit, so every one of those can be built from it. Order-level files would lose which products were bought.
- **Events as JSON lines.** Events are append-only and large (about 1.16 million rows, 455 MB). One JSON object per line can be read, split and processed line by line (as PySpark does) without loading the whole file. A JSON array would have to be parsed in one piece.
- **Statuses in the pipeline's vocabulary.** The site has nine order statuses; the pipeline uses five (R05). The export translates them, and keeps the site's own value in `source_status` so nothing is lost.

## Customers: `customers.csv`

Only accounts with `role = 'customer'` (staff accounts are left out). **No password or password hash.**

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| `customer_id` | integer | no | **PK**. `users.id` |
| `customer_name` | string | no | First and last name |
| `email` | string | no | Unique in the source. Real provider domains rewritten to `example.com` (R11); typo domains kept |
| `phone` | string | yes | As typed: format varies (simulator noise) |
| `city` | string | yes | From the customer's main address: the default active one, else the newest. Mixed case in the source (R10). Empty if they never saved an address |
| `state` | string | yes | Same address |
| `pincode` | string | yes | Same address; 6 digits |
| `role` | string | no | Always `customer` |
| `is_active` | 0/1 | no | 0 = deactivated by an admin. Rows are never deleted |
| `created_at` | timestamp | no | Sign-up time |
| `updated_at` | timestamp | no | Later of the user row and the address row |

## Products: `products.json`

| Field | Type | Null | Notes |
| --- | --- | --- | --- |
| `product_id` | integer | no | **PK** |
| `product_name` | string | no | |
| `slug` | string | no | Unique; used in page URLs (`/product/<slug>`) |
| `sku` | string | no | Product SKU; variants have their own |
| `brand` | string | yes | Made-up brands |
| `description` | string | yes | Missing on about 10% (simulator noise) |
| `category_id` | integer | no | **FK** to the leaf category |
| `category_name` | string | no | Leaf category, e.g. `Mobiles` |
| `parent_category_name` | string | yes | Top-level category, e.g. `Electronics` |
| `price` | number (₹) | no | Regular price (`base_price`). A variant may override it; the price actually charged is on each order line |
| `sale_price` | number (₹) | yes | Sale price, when one is set |
| `sale_start`, `sale_end` | timestamp | yes | The sale runs in `[sale_start, sale_end)`; NULL means no limit on that side |
| `active` | boolean | no | `false` = hidden from the shop |
| `stock_quantity` | integer | no | Sum over the product's active variants |
| `variant_count` | integer | no | Active variants |
| `created_at` | timestamp | no | |
| `updated_at` | timestamp | no | Latest of the product, its variants (stock) and its categories, so a stock change counts as a change |

## Orders: `orders.csv`

One row per order line. `order_id` + `line_no` is unique.

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| `order_id` | integer | no | **PK part 1**. `orders.id` |
| `line_no` | integer | no | **PK part 2**. 1, 2, … within the order, in the order the lines were added |
| `order_number` | string | no | What the customer sees, e.g. `RH-20261222-0001` |
| `customer_id` | integer | no | **FK** → customers |
| `product_id` | integer | no | **FK** → products |
| `variant_id` | integer | no | **FK** → inventory |
| `sku` | string | no | Variant SKU |
| `quantity` | integer | no | ≥ 1 (R03) |
| `unit_price` | decimal (₹) | no | Price per unit when ordered, after any sale |
| `discount_per_unit` | decimal (₹) | no | Coupon discount spread over the units; 0.00 without a coupon |
| `line_total` | decimal (₹) | no | `quantity × (unit_price − discount_per_unit)`, within ₹0.01 (spreading a coupon rounds per unit). Prices include GST |
| `order_status` | string | no | `PLACED`, `SHIPPED`, `DELIVERED`, `CANCELLED` or `RETURNED` (R05) |
| `source_status` | string | no | The site's status, for reference (mapping below) |
| `shipping_city` | string | yes | City of the shipping address, as typed (R10) |
| `order_timestamp` | timestamp | no | When the order was placed |
| `updated_at` | timestamp | no | Later of the order and the line |

The order total (`payments.amount`) is the sum of its `line_total` plus shipping.

**Status mapping** (site → pipeline):

| Site status | `order_status` | Why |
| --- | --- | --- |
| `pending`, `confirmed`, `processing` | `PLACED` | Not yet shipped |
| `shipped` | `SHIPPED` | |
| `delivered` | `DELIVERED` | |
| `refund_requested` | `DELIVERED` | The customer asked to return it; the goods have not come back yet |
| `cancelled` | `CANCELLED` | |
| `returned`, `refunded` | `RETURNED` | Came back (`refunded`: and the money was paid back) |

## Payments: `payments.csv`

The shop stores one payment per order, on the order row, so this file has one row per order.
A declined card cancels the order; a retry is a new order with its own payment.

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| `payment_id` | string | no | **PK**. `PAY-` + the order id, 7 digits: `PAY-0000057` |
| `order_id` | integer | no | **FK** → orders |
| `order_number` | string | no | |
| `payment_method` | string | no | `COD`, `UPI`, `CARD`, `WALLET` (all mock providers) |
| `payment_status` | string | no | `SUCCESS`, `FAILED`, `PENDING` or `REFUNDED` (R06). Site `paid` → `SUCCESS` |
| `amount` | decimal (₹) | no | Order total, ≥ 0 (R04) |
| `currency` | string | no | Always `INR` |
| `payment_timestamp` | timestamp | no | When the payment started (the order was placed). Cash on delivery is collected later; `updated_at` shows the last change |
| `updated_at` | timestamp | no | |

`PENDING` is cash on delivery not yet collected. A cancelled cash-on-delivery order that was never paid stays `PENDING`.

## Inventory: `inventory.csv`

Stock is held per variant (for example "Blue / 256 GB"), so this file is at variant grain;
`product_id` is there for rolling it up to products.

| Column | Type | Null | Notes |
| --- | --- | --- | --- |
| `product_id` | integer | no | **FK** → products |
| `variant_id` | integer | no | **PK part 1** |
| `sku` | string | no | Unique |
| `warehouse_id` | string | no | **PK part 2**. Always `WH-001`: the shop has one warehouse |
| `stock_quantity` | integer | no | ≥ 0 (a database CHECK guarantees it). Equals the sum of the variant's `inventory_logs` changes |
| `low_stock_threshold` | integer | no | The admin dashboard warns below this |
| `is_active` | 0/1 | no | |
| `updated_at` | timestamp | no | |

## Website events: `events.jsonl`

One JSON object per line, ordered by `event_timestamp`. Two sources: page views (`pv-` ids) and
searches (`sr-` ids). A search shows up twice by design: once as a `page_view` of the search page
and once as a `search` event with the query and result count.

| Field | Type | Null | Notes |
| --- | --- | --- | --- |
| `event_id` | string | no | **PK**. `pv-<page_views.id>` or `sr-<search_logs.id>` |
| `event_type` | string | no | `page_view`, `product_view`, `cart_view`, `checkout_start` (address step), `checkout_payment` (payment step), `search` |
| `user_id` | integer | yes | **FK** → customers. NULL for guests, and for a member before they sign in |
| `session_id` | string | no | Browser session |
| `product_id` | integer | yes | Product viewed (`product_view`) or opened from the results (`search`) |
| `page_type` | string | no | `home`, `category`, `product`, `cart`, `checkout`, `search`, `other` |
| `page_url` | string | yes | Path in the shop, e.g. `/product/yoga-mat-6mm` (page views only) |
| `search_query` | string | yes | As typed: case, spaces and typos kept (searches only) |
| `results_count` | integer | yes | 0 = nothing found (searches only) |
| `device_type` | string | yes | `desktop`, `mobile`, `tablet` (page views only) |
| `browser` | string | yes | (page views only) |
| `utm_source` | string | yes | Campaign tag, landing pages only |
| `duration_seconds` | integer | yes | Time on the page; NULL when the tab was closed |
| `event_timestamp` | timestamp | no | When it happened |
| `updated_at` | timestamp | no | A page view is updated when its duration arrives |

The site does not record add-to-cart or purchase as events. Purchases are in `orders.csv`, and cart
outcomes are in the `carts` table (a later extract).

## Relationships

```
customers.customer_id ─┬─< orders.customer_id
                       └─< events.user_id            (nullable)
products.product_id ───┬─< orders.product_id
                       ├─< inventory.product_id
                       └─< events.product_id         (nullable)
inventory.variant_id ────< orders.variant_id
orders.order_id ─────────── payments.order_id        (one to one)
```

`scripts.verify_exports` checks every arrow above (except `variant_id`), that keys are unique, and
that there is one payment per order.

## Business rules

| ID | Rule | On failure |
| --- | --- | --- |
| **R01** | `customer_id`, `product_id` and `order_id` must not be null | Reject: `NULL_KEY` |
| **R02** | An order line must refer to an existing customer and product; a payment to an existing order | Reject: `ORPHAN_ID` |
| **R03** | `quantity` is a positive integer | Reject: `BAD_QUANTITY` |
| **R04** | `price`, `unit_price`, `line_total` and `amount` are not negative (₹) | Reject: `NEGATIVE_AMOUNT` |
| **R05** | `order_status` is one of `PLACED`, `SHIPPED`, `DELIVERED`, `CANCELLED`, `RETURNED` | Reject: `INVALID_STATUS` |
| **R06** | `payment_status` is one of `SUCCESS`, `FAILED`, `PENDING`, `REFUNDED` | Reject: `INVALID_STATUS` |
| **R07** | Timestamps are valid UTC ISO 8601, and fall inside the shop's life (not before 2025, not in the future) | Reject: `BAD_TIMESTAMP` |
| **R08** | Duplicates are found by business key; of rows that share a key, keep the one with the latest `updated_at` | Drop the others (count them) |
| **R09** | A missing or zero `line_total` is recalculated as `quantity × (unit_price − discount_per_unit)` when those are present (set `amount_recalculated = true`); otherwise the row is rejected. A missing payment `amount` is rejected | Reject: `MISSING_AMOUNT` |
| **R10** | City values are standardised: trim, Title Case, and known aliases mapped (`delhi`, `DELHI`, `new delhi` → `Delhi`; `bangalore` → `Bengaluru`; `bombay` → `Mumbai`) | Fix in place |
| **R11** | No real personal data in any file: synthetic people only, no password hashes, no real mail-provider domains | Export rewrites the domain; verify fails if one is left; cleaning rejects the row: `REAL_EMAIL_DOMAIN` |
| **R12** | `stock_quantity` and `low_stock_threshold` are not negative | Reject: `NEGATIVE_STOCK` |
| **R13** | `event_type` is one of the known types (the catalog's list) | Reject: `INVALID_EVENT_TYPE` |
| **R14** | Revenue counts only order lines whose `order_status` is `PLACED`, `SHIPPED` or `DELIVERED`; `CANCELLED` and `RETURNED` lines are not revenue | Not a cleaning rule: no row is rejected. Applied when revenue is aggregated (B7), by `apply_revenue_filter()` in `data-platform/pipeline/common/revenue.py` |

Checks that are not business rules, but keep a row from being read wrongly:

| ID | Check | On failure |
| --- | --- | --- |
| **ENC01** | Text has no encoding damage: no mojibake (`PunÃ©`), no bytes that were not UTF-8 | Repair in place and set `encoding_repaired = true`; reject (`ENCODING`) only what cannot be repaired, such as a `�` already in the source |
| **SCH01** | Every value fits its catalog type (integer, decimal, ISO 8601 timestamp, boolean), and the record can be parsed at all | Reject: `BAD_TYPE` or `MALFORMED_RECORD` |
| **SCH02** | A NOT NULL column (other than the keys, R01) has a value | Reject: `MISSING_VALUE` |
| **SCH03** | Any other column with an allowed list in the catalog (`role`, `currency`, `payment_method`, `page_type`, `device_type`, …) holds an allowed value | Reject: `NOT_ALLOWED` |

**How the cleaning jobs apply them (phase B5).** The rules run in a fixed order per dataset and a
row is rejected by the **first** one it breaks, so each rejected row has exactly one `rule_id`
(`R05`), `reject_code` (`INVALID_STATUS`) and a `reject_reason` a person can read
(`order_status 'PARTIAL' is not one of PLACED, …`), plus `source_file`, `source_row` (the 0-based
data row in the raw file), `run_id` and `rejected_at`. The order is: SCH01 (malformed), R01, SCH01
(types), ENC01, R02, R07, then the dataset's own rules, then SCH03 and SCH02. R02 comes early on
purpose: an orphan row copied from a row with another defect is reported as the orphan it is.

Notes on the rules:

- **R07, the time window.** The data starts in 2025 (the oldest sign-ups in the simulated history) and ends at the export time. Epoch zero (`1970-01-01`) and dates like 2099 are rejected.
- **R08, events.** A duplicate event has the same `event_id`; its copy may differ by milliseconds. Keep one.
- **R09, zero amounts.** No line in this shop costs ₹0 (the cheapest is ₹69.00), so a zero `line_total` is treated like a missing one. A missing amount is never turned into 0: it is rebuilt (`amount_recalculated = true` in processed orders) or the row is rejected. A payment has nothing to rebuild from, so a missing payment amount is always rejected.
- **R10, the aliases.** The data itself (checked 2026-12-28) holds 89 spellings of 39 cities among customers and 92 in shipping addresses, and they differ only in casing (`delhi`, `DELHI`, `Delhi`). The alias list (`CITY_ALIASES` in `data-platform/pipeline/common/cleaning_rules.py`) adds the older names of those same cities (`bombay`, `bangalore`, `gurgaon`, `madras`, …) and maps them to the spelling the data already uses.
- **ENC01, the repair.** Two kinds of damage can be undone exactly. Mojibake (`PunÃ©`: UTF-8 bytes that were decoded as Windows-1252) is encoded back to Windows-1252 and decoded as UTF-8 (`Puné`). A row of raw Latin-1 bytes (`Pun\xe9`) is read byte for byte and decoded as Latin-1. Either way the row stays, with `encoding_repaired = true` in processed customers and products, so the repaired rows can be counted and checked. A `�` (U+FFFD) that was already in the source means the original character is lost: that row is still rejected. Repair runs before R10, so `PunÃ©` becomes `Puné` and then the standard city spelling.
- **R14, revenue.** Cancelled and returned orders are valid data and stay in processed/ (they matter for cancellation and return rates). They are left out only when revenue is summed. `refund_requested` maps to `DELIVERED` (the goods have not come back), so it is revenue until it becomes `RETURNED`. Every aggregate that reports revenue calls `apply_revenue_filter()`; none filters statuses on its own, so "revenue" means the same thing in every table.
- **R07 and late events.** `received_at` is never checked against the window or changed: a late event arrived after it happened, which is not an error.
- **R11, email domains.** The simulator gave its made-up shoppers addresses at real mail providers (`gmail.com`, `yahoo.com`, …), and the database keeps them. The export rewrites every domain on the known-provider list (`REAL_EMAIL_DOMAINS` in `backend/scripts/verify_exports.py`) to `example.com` and keeps the part before the `@`: `isaac_bakshi@yahoo.com` → `isaac_bakshi@example.com`. The simulator's typo domains (`gmai.com`, `yahoo.co`, `outlok.com`, …) are not providers and stay, so the pipeline can still find them. A domain on neither list stays too, but the export prints a warning for a person to decide. `verify_exports` fails if a known provider is left.

## Dirty files: `data/dirty/`

`scripts.generate_dirty_data` copies the clean files and adds **systematic** defects, the edge
cases the pipeline must handle, on top of the **realistic** mess the simulator already put in the
database (phone formats, email typos, city casing, duplicate people, missing descriptions, copied
reviews; see `docs/SIMULATOR.md`). The two are kept apart on purpose: the simulator shows how real
users behave; the generator gives the cleaning jobs exact, countable test cases.

`--dirty-rate` (default 0.05) is about the share of rows changed in each file. `--seed` (default 42)
makes the output repeatable: the same input, seed and rate give byte-identical files.

| Defect (`noise_type`) | Share at 0.05 | Files | What changes | Expected handling |
| --- | --- | --- | --- | --- |
| `duplicate_row` | 2% | orders, payments, events | A copy of the row right after it, same business key. Orders and payments: `updated_at` 1 s–1 h later. Events: `event_timestamp` 1–500 ms later | R08 |
| `null_or_zero_amount` | 1% | orders (`line_total`), payments (`amount`) | Empty or `0.00`. On a quarter of the order lines `unit_price` is emptied too, so the amount cannot be rebuilt | R09: recalculate, or reject |
| `orphan_id` | 1% | orders, payments | Extra rows: order lines whose `customer_id` or `product_id` does not exist; payments for an `order_id` that does not exist | R02 |
| `invalid_status` | 1% | orders, payments | `PROCESSING`, `PARTIAL`, `UNKNOWN` or empty | R05, R06 |
| `late_event` | 2% | events | The event keeps its true `event_timestamp` but arrives 1–7 days later: moved to the end of the file, `received_at` days after it happened | Accept; partition by `event_timestamp` |
| `bad_timestamp` | 0.5% | orders (`order_timestamp`), events (`event_timestamp`) | `1970-01-01T00:00:00Z`, a date in 1970, or one in 2099 | R07 |
| `encoding` | 1% | customers (`city`), products (`product_name`) | Mojibake (`Puné` saved as UTF-8 and read as Windows-1252: `PunÃ©`). Half of the customer rows hold raw Latin-1 bytes instead, which are not valid UTF-8: a strict UTF-8 reader fails on the file | Repair or flag, then R10 |
| `schema_drift` | one file | `inventory_legacy.csv` | The inventory in an older layout: no `warehouse_id`, an extra `last_counted_by` column | Map to the current layout |

**Every dirty event has `received_at`**, when the pipeline received it: a few seconds after
`event_timestamp`, or days after it for late events. The clean file has no such field.

### `answer_key.json`

```json
{
  "run_seed": 42,
  "dirty_rate": 0.05,
  "files": {"orders.csv": {"input_rows": 20562, "output_rows": 21179}, "...": {}},
  "injections": [
    {"file": "orders.csv", "row_index": 151, "noise_type": "null_or_zero_amount", "column": "line_total",
     "original_value": "699.00", "dirty_value": "0.00", "business_key": {"order_id": 102, "line_no": 2},
     "expected_handling": "recalculate quantity × (unit_price − discount_per_unit), amount_recalculated = true (R09)"}
  ],
  "summary": {"total_rows_affected": 54110, "by_type": {"...": 0}, "by_file": {"...": 0}}
}
```

- `row_index` is the 0-based data row in the dirty file: the CSV header is not counted; for JSON it is the array index, for JSONL the line.
- Each row has at most one defect, so every entry is exact.
- Inserted rows (`orphan_id`) have `"inserted": true` and no original value.
- Duplicates point at the row they copy with `duplicate_of_row`.
- A file-level defect (`schema_drift`) has `row_index: null`.

Phase B5's tests compare the cleaning output with this file: every listed row must be rejected,
fixed or deduplicated as its `expected_handling` says, and nothing else may be.

## Gold datasets: `data/lake/analytics/` (phases B6 and B7)

Every Gold dataset is Parquet (Snappy), in `<folder>/batch_id=<the processed batch it was built
from>/`, with a `_manifest.json` (inputs and their row counts, the checks that passed, run_id).
The large ones are partitioned by month instead (phase B8): `<folder>/<year column>=YYYY/<month
column>=M/`, one manifest at the top, and two more columns in every row, the partition columns
(`order_year`/`order_month` in enriched-orders and fact_sales, `year`/`month` in daily-sales and
payment-analysis; monthly-sales uses its `sale_year`) and `batch_id`. Processed events have
`event_year`/`event_month` and `batch_id` the same way. The partition months are IST months.
Money is ₹ (`decimal`), to the paisa. Dates are Indian dates (IST, Asia/Kolkata): an order placed
at 18:45 UTC on 1 December counts for 2 December. Revenue is R14. Every row also has the `run_id`
that wrote it.

### `enriched-orders/`: one row per order line

Processed orders LEFT JOIN customers (on `customer_id`) LEFT JOIN products (on `product_id`).
Exactly as many rows as processed orders, or the job fails.

| Column | Type | Notes |
| --- | --- | --- |
| `order_id`, `line_no` | integer | The grain: one order line |
| `customer_id`, `product_id` | integer | Natural keys |
| `quantity` | integer | |
| `unit_price`, `discount_per_unit`, `line_total` | decimal | ₹; `line_total` = what the line cost, after discount, GST included |
| `amount_recalculated` | boolean | R09 rebuilt `line_total` |
| `order_status` | string | PLACED, SHIPPED, DELIVERED, CANCELLED or RETURNED (all of them: R14 is applied later) |
| `order_timestamp`, `updated_at` | timestamp | UTC |
| `customer_name`, `email`, `city` | string | From customers. `Unknown` when the customer was not found (`email` is then null); `city` is also `Unknown` for a known customer without one |
| `product_name`, `category`, `price` | string, string, decimal | From products (`category` is the product's `category_name`). `Unknown` (and `price` null) when the product was not found |
| `customer_found`, `product_found` | boolean | false: the key had no match. The job logs how many such lines (orphans) there are |

### `order-payment-summary/`: one row per order that has payments

| Column | Type | Notes |
| --- | --- | --- |
| `order_id` | integer | |
| `total_paid` | decimal | ₹, the sum of `SUCCESS` payments only; 0.00 if none succeeded |
| `payment_count`, `successful_payment_count` | integer | All attempts; successful ones |
| `latest_payment_method`, `latest_payment_status`, `latest_payment_timestamp` | string, string, timestamp | Of the latest attempt by `payment_timestamp` |

Payments are kept out of `enriched-orders` on purpose: they belong to an order, not to a line, and
joining them to lines would repeat each payment once per line.

### `star-schema/`: a fact table and three dimensions

| Table | Grain | Columns |
| --- | --- | --- |
| `fact_sales` | one order line | `sale_key` (surrogate), `order_id`, `line_no`, `customer_key`, `product_key`, `date_key`, `quantity`, `unit_price`, `line_total`, `discount_per_unit`, `customer_found`, `product_found`, `order_status`, `order_timestamp` |
| `dim_customer` | one customer, plus Unknown | `customer_key` (surrogate; −1 = Unknown), `customer_id`, `customer_name`, `email`, `city` |
| `dim_product` | one product, plus Unknown | `product_key` (surrogate; −1 = Unknown), `product_id`, `product_name`, `category`, `price`, `active` |
| `dim_date` | one IST calendar day | `date_key` (integer `YYYYMMDD`), `full_date`, `year`, `month`, `day`, `day_of_week` (1 = Monday … 7 = Sunday), `day_name`, `month_name`, `is_weekend`, `quarter` |

Surrogate keys are numbered 1, 2, 3, … in natural-key order. `dim_date` runs from 30 days before
the first order's date to 30 days after the last. Every `customer_key`, `product_key` and
`date_key` in `fact_sales` is in its dimension (the job checks, and fails otherwise).

### Sales aggregates (B7, from `enriched-orders`, R14 applied)

| Dataset | Grain | Columns |
| --- | --- | --- |
| `daily-sales/` | IST day | `sale_date`, `total_revenue` (₹), `total_orders` (distinct orders), `total_items_sold` (units), `avg_order_value` (₹, revenue ÷ orders) |
| `monthly-sales/` | IST month | `sale_year`, `sale_month`, the same four measures, `revenue_growth_pct` (% against the previous month, rounded to 2 places; null for the first month, or if the previous month had no revenue) |
| `product-performance/` | product | `product_id`, `product_name`, `category`, `total_revenue`, `total_quantity_sold`, `order_count`, `avg_unit_price` (₹, mean of the lines' `unit_price`) |
| `customer-analysis/` | customer | `customer_id`, `customer_name`, `city`, `total_revenue`, `order_count`, `first_order_date`, `last_order_date`, `avg_order_value` |

Only products and customers that have revenue appear. Before publishing, the job checks that
`SUM(total_revenue)` is the same, to the paisa, in all four tables and in revenue computed straight
from `enriched-orders` with SQL, that orders and units add up too, and it recalculates three days
(first, middle, last) in plain Python and logs them.

### Payment aggregates (B7, from processed payments)

| Dataset | Grain | Columns |
| --- | --- | --- |
| `payment-analysis/` | IST day × payment method | `payment_date`, `payment_method`, `total_payments`, `successful_count`, `failed_count`, `pending_count`, `refunded_count`, `success_rate` (successful ÷ total, 4 places), `total_amount_successful` (₹) |
| `payment-method-summary/` | payment method | `payment_method`, `total_count`, `successful_count`, `failed_count`, `success_rate`, `total_amount` (₹, all attempts), `avg_amount` (₹) |

Every method in the catalog (`CARD`, `UPI`, `COD`, `WALLET`) has a summary row, used or not; with no
payments, `success_rate` and `avg_amount` are null rather than a division by zero. Payments are not
revenue: R14 applies to order lines.

### Inventory aggregates (B7, from processed inventory and products)

| Dataset | Grain | Columns |
| --- | --- | --- |
| `inventory-status/` | variant × warehouse | `product_id`, `variant_id`, `sku`, `product_name`, `category`, `warehouse_id`, `stock_quantity`, `low_stock_threshold`, `stock_level`, `needs_reorder` |
| `low-stock-alerts/` | variant × warehouse, stock ≤ 10 | `product_id`, `variant_id`, `sku`, `product_name`, `category`, `warehouse_id`, `stock_quantity`, `alert_level` (`OUT_OF_STOCK` or `LOW`) |

`stock_level`: `OUT_OF_STOCK` at 0, `LOW` at 1–10, `NORMAL` at 11–100, `HIGH` above 100.
`needs_reorder` is true at 10 or fewer. These are shop-wide thresholds; each variant's own
`low_stock_threshold` (the shop's warning level) is kept alongside.
