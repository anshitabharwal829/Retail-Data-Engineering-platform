# Aggregations (phase B7)

Report tables built from the Gold and Silver layers, written as Parquet (Snappy) to
`data/lake/analytics/<dataset>/batch_id=<input batch>/`, or, for `daily-sales`, `monthly-sales`
and `payment-analysis`, partitioned by month (`year=2026/month=11/`; phase B8).

| Job (`--job`) | Module | Reads | Writes |
| --- | --- | --- | --- |
| `sales` | `sales_aggregation.py` | `analytics/enriched-orders` | `daily-sales`, `monthly-sales`, `product-performance`, `customer-analysis` |
| `payments` | `payment_analysis.py` | `processed/payments` | `payment-analysis`, `payment-method-summary` |
| `inventory` | `inventory_analysis.py` | `processed/inventory`, `processed/products` | `inventory-status`, `low-stock-alerts` |

```bash
docker compose run --rm pipeline python -m pipeline.aggregation                 # all three
docker compose run --rm pipeline python -m pipeline.aggregation --job sales
docker compose run --rm pipeline python -m pipeline.aggregation \
    --input-dir /data/test-lake/analytics --output-dir /data/test-lake/analytics --processed-dir /data/test-lake/processed
```

## The revenue rule (R14)

**Revenue = `SUM(line_total)` over order lines with `order_status` in `PLACED`, `SHIPPED`,
`DELIVERED`.** `CANCELLED` and `RETURNED` lines are not revenue. All amounts are ₹.

It lives in one place, `pipeline/common/revenue.py`:

```python
from pipeline.common.revenue import apply_revenue_filter

revenue_lines = apply_revenue_filter(enriched_orders)
```

Every aggregation that computes revenue **must** use `apply_revenue_filter()`, never its own
`order_status` filter, so that "revenue" is the same number in every table and dashboard.

This is a **business filter, not a cleaning rule.** Cancelled and returned orders are correct
data: cleaning keeps them in `processed/orders`, the join keeps them in `enriched-orders` and
`fact_sales`, and other questions (cancellation rate, returns) need them. They are left out only
at the moment revenue is summed. The rule is R14 in
[`docs/data-dictionary.md`](../../../docs/data-dictionary.md#business-rules).

## Dates

`sale_date` and `payment_date` are Indian (IST) dates of the UTC timestamps
(`pipeline.common.gold.ist_date`).

## Reconciliation

A job that fails a check raises `GoldError`, logs it, and publishes nothing; the others still run,
and the exit code is 1.

- **sales:** revenue straight from `enriched-orders` (Spark SQL) = the sum of `total_revenue` in
  each of the four tables, to the paisa; daily orders and units add up; three days (first, middle,
  last) recalculated in plain Python match `daily-sales`, and their values are logged
  (`"message": "Hand-calculated check"` in `data/logs/aggregation/`).
- **payments:** `total_payments` and `total_count` each add up to the processed payments; the
  four status counts add up too.
- **inventory:** one status row per inventory row; one alert per row with 10 or fewer units.

## Thresholds

| `stock_quantity` | `stock_level` | `needs_reorder` |
| --- | --- | --- |
| 0 | `OUT_OF_STOCK` | true |
| 1–10 | `LOW` | true |
| 11–100 | `NORMAL` | false |
| 101 and more | `HIGH` | false |

`success_rate` is successful ÷ total payments, rounded to 4 places, and null when there are no
payments (a method nobody used still has a row in `payment-method-summary`).
