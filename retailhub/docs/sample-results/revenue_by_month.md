# Question 1: revenue by day, month and city

Generated 2026-12-28 from the lake's batch `20261228T064511Z-254b0cf8` with DuckDB (`python -m pipeline.query.sample_results`). Amounts are ₹; dates are Indian (IST) dates. Email addresses, if any, are shown as `***@example.com`.

## Question 1: revenue by month, computed directly from the order lines in enriched-orders. Compare it with the next query (the monthly-sales aggregate): they must agree to the paisa.

From `sql/revenue_analysis.sql`. Applies R14

```sql
SELECT year(order_timestamp::DATE)       AS sale_year,
       month(order_timestamp::DATE)      AS sale_month,
       sum(line_total)                   AS total_revenue,
       count(DISTINCT order_id)          AS total_orders,
       sum(quantity)                     AS total_items_sold
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')  -- R14
GROUP BY ALL
ORDER BY sale_year, sale_month
```

| sale_year | sale_month | total_revenue | total_orders | total_items_sold |
| --- | --- | --- | --- | --- |
| 2026 | 9 | 1,552,166.25 | 943 | 1721 |
| 2026 | 10 | 7,122,504.40 | 4066 | 7613 |
| 2026 | 11 | 8,461,310.54 | 5159 | 9546 |
| 2026 | 12 | 4,120,129.33 | 2425 | 4547 |

## Question 1: revenue by month from the monthly-sales aggregate (built by the B7 job).

From `sql/revenue_analysis.sql`. Applies R14 (the aggregate applied it when it was built)

```sql
SELECT sale_year, sale_month, total_revenue, total_orders, total_items_sold, avg_order_value
FROM read_parquet('data/lake/analytics/monthly-sales/**/*.parquet')
ORDER BY sale_year, sale_month
```

| sale_year | sale_month | total_revenue | total_orders | total_items_sold | avg_order_value |
| --- | --- | --- | --- | --- | --- |
| 2026 | 9 | 1,552,166.25 | 943 | 1721 | 1,645.99 |
| 2026 | 10 | 7,122,504.40 | 4066 | 7613 | 1,751.72 |
| 2026 | 11 | 8,461,310.54 | 5159 | 9546 | 1,640.11 |
| 2026 | 12 | 4,120,129.33 | 2425 | 4547 | 1,699.02 |

## Question 1: revenue by city (top 10): where the money comes from (the customer's city).

From `sql/revenue_analysis.sql`. Applies R14

```sql
SELECT city,
       sum(line_total)          AS total_revenue,
       count(DISTINCT order_id) AS orders
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')  -- R14
GROUP BY city
ORDER BY total_revenue DESC, city
LIMIT 10
```

| city | total_revenue | orders |
| --- | --- | --- |
| Delhi | 2,909,754.58 | 1788 |
| Mumbai | 2,226,989.47 | 1424 |
| Bengaluru | 2,121,897.41 | 1246 |
| Chennai | 1,335,797.88 | 675 |
| Chandigarh | 1,160,767.08 | 580 |
| Hyderabad | 1,024,919.84 | 670 |
| Lucknow | 934,615.65 | 544 |
| Kolkata | 926,587.26 | 465 |
| Ahmedabad | 860,093.58 | 470 |
| Pune | 715,610.03 | 422 |
