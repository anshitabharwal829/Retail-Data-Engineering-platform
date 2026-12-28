-- ═══════════════════════════════════════════════════════
-- Revenue Rule (R14): Revenue includes only orders with
-- status IN ('PLACED', 'SHIPPED', 'DELIVERED').
-- CANCELLED and RETURNED orders are excluded.
-- Queries that compute revenue MUST apply this filter.
-- See: pipeline/common/revenue.py
-- ═══════════════════════════════════════════════════════
-- Revenue analysis (phases B8, B9): questions 1 and 7. Run with:
--   docker compose run --rm -T pipeline python -m pipeline.query --file sql/revenue_analysis.sql
-- Amounts are ₹; dates are Indian (IST) dates (the query session's time zone is Asia/Kolkata).
-- Each query's comment says which question it answers, whether it applies R14, and the
-- docs/sample-results/ file it is saved to (Sample:).

-- Question 1: revenue by month, computed directly from the order lines in enriched-orders.
-- Compare it with the next query (the monthly-sales aggregate): they must agree to the paisa.
-- Applies R14
-- Sample: revenue_by_month
SELECT year(order_timestamp::DATE)       AS sale_year,
       month(order_timestamp::DATE)      AS sale_month,
       sum(line_total)                   AS total_revenue,
       count(DISTINCT order_id)          AS total_orders,
       sum(quantity)                     AS total_items_sold
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')  -- R14
GROUP BY ALL
ORDER BY sale_year, sale_month;

-- Question 1: revenue by month from the monthly-sales aggregate (built by the B7 job).
-- Applies R14 (the aggregate applied it when it was built)
-- Sample: revenue_by_month
SELECT sale_year, sale_month, total_revenue, total_orders, total_items_sold, avg_order_value
FROM read_parquet('data/lake/analytics/monthly-sales/**/*.parquet')
ORDER BY sale_year, sale_month;

-- Question 1: revenue by day, computed directly from enriched-orders, next to the daily-sales
-- aggregate. difference must be 0.00 on every day.
-- Applies R14
SELECT d.sale_date, d.total_revenue AS from_order_lines, s.total_revenue AS from_daily_sales,
       d.total_revenue - s.total_revenue AS difference
FROM (SELECT order_timestamp::DATE AS sale_date, sum(line_total) AS total_revenue
      FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
      WHERE order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')  -- R14
      GROUP BY ALL) AS d
FULL JOIN read_parquet('data/lake/analytics/daily-sales/**/*.parquet') AS s USING (sale_date)
ORDER BY sale_date;

-- Question 1: revenue by city (top 10): where the money comes from (the customer's city).
-- Applies R14
-- Sample: revenue_by_month
SELECT city,
       sum(line_total)          AS total_revenue,
       count(DISTINCT order_id) AS orders
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')  -- R14
GROUP BY city
ORDER BY total_revenue DESC, city
LIMIT 10;

-- Question 1: daily revenue trend, with a 7-day moving average to smooth out the weekdays.
-- Applies R14 (daily-sales applied it)
SELECT sale_date,
       total_revenue,
       round(avg(total_revenue) OVER (ORDER BY sale_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 2) AS revenue_7day_avg
FROM read_parquet('data/lake/analytics/daily-sales/**/*.parquet')
ORDER BY sale_date;

-- Question 7: month-over-month growth computed from daily-sales: add up each month's days, then
-- compare each month with the one before (NULL for the first month). It must equal monthly-sales'
-- revenue_growth_pct, shown beside it.
-- Applies R14 (daily-sales applied it)
-- Sample: monthly_growth
WITH months AS (
    SELECT year AS sale_year, month AS sale_month, sum(total_revenue) AS total_revenue
    FROM read_parquet('data/lake/analytics/daily-sales/**/*.parquet')
    GROUP BY ALL
)
SELECT m.sale_year, m.sale_month, m.total_revenue,
       lag(m.total_revenue) OVER (ORDER BY m.sale_year, m.sale_month) AS previous_month_revenue,
       round(100 * (m.total_revenue - lag(m.total_revenue) OVER (ORDER BY m.sale_year, m.sale_month))
             / nullif(lag(m.total_revenue) OVER (ORDER BY m.sale_year, m.sale_month), 0), 2) AS growth_pct_from_daily,
       s.revenue_growth_pct AS growth_pct_from_monthly_sales
FROM months AS m
JOIN read_parquet('data/lake/analytics/monthly-sales/**/*.parquet') AS s USING (sale_year, sale_month)
ORDER BY m.sale_year, m.sale_month;
