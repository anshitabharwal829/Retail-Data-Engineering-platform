# Question 5: cancelled and returned orders

Generated 2026-12-28 from the lake's batch `20261228T064511Z-254b0cf8` with DuckDB (`python -m pipeline.query.sample_results`). Amounts are ₹; dates are Indian (IST) dates. Email addresses, if any, are shown as `***@example.com`.

## Question 5: count and percentage of orders by status, with the order lines' value.

From `sql/cancelled_returned_analysis.sql`. Does NOT apply R14 — intentionally includes all statuses

```sql
SELECT order_status,
       count(DISTINCT order_id)                                                   AS orders,
       round(100.0 * count(DISTINCT order_id) / sum(count(DISTINCT order_id)) OVER (), 2) AS orders_pct,
       sum(line_total)                                                            AS line_total,
       order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')                         AS counts_as_revenue
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
GROUP BY order_status
ORDER BY orders DESC, order_status
```

| order_status | orders | orders_pct | line_total | counts_as_revenue |
| --- | --- | --- | --- | --- |
| DELIVERED | 12,125 | 89.74 | 20,474,787.36 | true |
| CANCELLED | 673 | 4.98 | 1,096,585.10 | false |
| SHIPPED | 356 | 2.63 | 545,882.65 | true |
| RETURNED | 246 | 1.82 | 391,992.33 | false |
| PLACED | 112 | 0.83 | 235,440.51 | true |

## Question 5: lost revenue by status (CANCELLED vs RETURNED), and as a share of all order value.

From `sql/cancelled_returned_analysis.sql`. Does NOT apply R14 — intentionally includes all statuses

```sql
SELECT order_status,
       count(DISTINCT order_id)                                AS orders,
       sum(line_total)                                         AS lost_revenue,
       round(100.0 * sum(line_total) / (SELECT sum(line_total)
             FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')), 2) AS pct_of_all_order_value
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status IN ('CANCELLED', 'RETURNED')
GROUP BY order_status
ORDER BY order_status
```

| order_status | orders | lost_revenue | pct_of_all_order_value |
| --- | --- | --- | --- |
| CANCELLED | 673 | 1,096,585.10 | 4.82 |
| RETURNED | 246 | 391,992.33 | 1.72 |

## Question 5: cancellation and return rate by month (of all orders placed that month).

From `sql/cancelled_returned_analysis.sql`. Does NOT apply R14 — intentionally includes all statuses

```sql
SELECT order_year AS year, order_month AS month,
       count(DISTINCT order_id)                                                       AS orders,
       count(DISTINCT order_id) FILTER (WHERE order_status = 'CANCELLED')             AS cancelled,
       count(DISTINCT order_id) FILTER (WHERE order_status = 'RETURNED')              AS returned,
       round(100.0 * count(DISTINCT order_id) FILTER (WHERE order_status = 'CANCELLED') / count(DISTINCT order_id), 2) AS cancel_rate_pct,
       round(100.0 * count(DISTINCT order_id) FILTER (WHERE order_status = 'RETURNED') / count(DISTINCT order_id), 2)  AS return_rate_pct
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
GROUP BY ALL
ORDER BY year, month
```

| year | month | orders | cancelled | returned | cancel_rate_pct | return_rate_pct |
| --- | --- | --- | --- | --- | --- | --- |
| 2026 | 9 | 1017 | 56 | 18 | 5.51 | 1.77 |
| 2026 | 10 | 4405 | 232 | 107 | 5.27 | 2.43 |
| 2026 | 11 | 5524 | 265 | 100 | 4.8 | 1.81 |
| 2026 | 12 | 2566 | 120 | 21 | 4.68 | 0.82 |

## Question 5: top 10 products by cancellation count (orders cancelled that contained the product).

From `sql/cancelled_returned_analysis.sql`. Does NOT apply R14 — intentionally includes all statuses

```sql
SELECT product_id, product_name, category,
       count(DISTINCT order_id)  AS cancelled_orders,
       sum(quantity)             AS cancelled_units,
       sum(line_total)           AS cancelled_value
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status = 'CANCELLED'
GROUP BY ALL
ORDER BY cancelled_orders DESC, cancelled_value DESC, product_id
LIMIT 10
```

| product_id | product_name | category | cancelled_orders | cancelled_units | cancelled_value |
| --- | --- | --- | --- | --- | --- |
| 136 | Rangoli Printed Dupatta | Women | 188 | 225 | 89,390.16 |
| 44 | Wooden Stacking Blocks | Building Sets | 84 | 93 | 50,644.30 |
| 158 | The Spice Atlas: Biography | Non-fiction | 69 | 86 | 51,887.08 |
| 137 | Bean Bazaar Tulsi Green Tea | Beverages | 53 | 64 | 40,956.18 |
| 115 | Akhada Home Foam Roller | Fitness | 52 | 71 | 48,599.96 |
| 193 | Khadiwala Comfort Track Pants | Men | 31 | 38 | 26,490.40 |
| 65 | Kesar Glow Long Wear Liquid Lipstick | Makeup | 26 | 31 | 14,389.89 |
| 204 | Rasoi Smart Idli Maker | Cookware | 22 | 26 | 16,274.00 |
| 72 | FitDesi Pro Gym Gloves | Fitness | 21 | 28 | 8,225.77 |
| 98 | UrbanThread Floral Kurta Set | Women | 20 | 28 | 75,472.00 |

## Question 5: top 10 cities by return rate (returned orders out of all orders from the city).

From `sql/cancelled_returned_analysis.sql`. Does NOT apply R14 — intentionally includes all statuses

```sql
SELECT city,
       count(DISTINCT order_id)                                                    AS orders,
       count(DISTINCT order_id) FILTER (WHERE order_status = 'RETURNED')           AS returned,
       round(100.0 * count(DISTINCT order_id) FILTER (WHERE order_status = 'RETURNED') / count(DISTINCT order_id), 2) AS return_rate_pct,
       sum(line_total) FILTER (WHERE order_status = 'RETURNED')                    AS returned_value
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
GROUP BY city
ORDER BY return_rate_pct DESC, orders DESC, city
LIMIT 10
```

| city | orders | returned | return_rate_pct | returned_value |
| --- | --- | --- | --- | --- |
| Varanasi | 17 | 1 | 5.88 | 2,991.00 |
| Guwahati | 56 | 3 | 5.36 | 4,796.20 |
| Nashik | 85 | 4 | 4.71 | 7,539.00 |
| Thiruvananthapuram | 124 | 5 | 4.03 | 7,320.00 |
| Ludhiana | 116 | 4 | 3.45 | 4,230.00 |
| Madurai | 59 | 2 | 3.39 | 2,596.00 |
| Kolkata | 511 | 15 | 2.94 | 20,755.00 |
| Nagpur | 223 | 6 | 2.69 | 14,155.00 |
| Vadodara | 152 | 4 | 2.63 | 2,245.00 |
| Jodhpur | 76 | 2 | 2.63 | 2,895.00 |
