-- Revenue analysis (phase B8). Run with:
--   docker compose run --rm -T pipeline python -m pipeline.query --file sql/revenue_analysis.sql
-- Revenue is R14: line_total (₹) of PLACED, SHIPPED and DELIVERED order lines. The precomputed
-- aggregates already apply it; queries on enriched-orders apply it in their WHERE clause.
-- Dates are Indian (IST) dates.

-- Total revenue by month: how much the shop sold each month, and the change from the month before
SELECT sale_year, sale_month, total_revenue, total_orders, avg_order_value, revenue_growth_pct
FROM read_parquet('data/lake/analytics/monthly-sales/**/*.parquet')
ORDER BY sale_year, sale_month;

-- Revenue by city (top 10): where the money comes from (the customer's city)
SELECT city,
       sum(line_total)          AS total_revenue,
       count(DISTINCT order_id) AS orders
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')  -- R14
GROUP BY city
ORDER BY total_revenue DESC
LIMIT 10;

-- Revenue by category: which kinds of product sell, and their share of all revenue
SELECT category,
       sum(line_total)                                               AS total_revenue,
       sum(quantity)                                                 AS items_sold,
       round(100 * sum(line_total) / sum(sum(line_total)) OVER (), 2) AS revenue_share_pct
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')  -- R14
GROUP BY category
ORDER BY total_revenue DESC;

-- Daily revenue trend: revenue per day with a 7-day moving average to smooth out weekdays
SELECT sale_date,
       total_revenue,
       round(avg(total_revenue) OVER (ORDER BY sale_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 2) AS revenue_7day_avg
FROM read_parquet('data/lake/analytics/daily-sales/**/*.parquet')
ORDER BY sale_date;
