-- Customer analysis (phase B8). Run with:
--   docker compose run --rm -T pipeline python -m pipeline.query --file sql/customer_analysis.sql
-- Spend is revenue (R14). Amounts are ₹; dates are Indian (IST) dates.

-- Top 10 customers by total spend: the shop's best customers
SELECT customer_id, customer_name, city, total_revenue, order_count, avg_order_value, first_order_date, last_order_date
FROM read_parquet('data/lake/analytics/customer-analysis/**/*.parquet')
ORDER BY total_revenue DESC, customer_id
LIMIT 10;

-- Customer count by city: where the shop's customers live, and how many of them have bought something
SELECT c.city,
       count(*)              AS customers,
       count(a.customer_id)  AS customers_who_bought
FROM read_parquet('data/lake/processed/customers/**/*.parquet') AS c
LEFT JOIN read_parquet('data/lake/analytics/customer-analysis/**/*.parquet') AS a USING (customer_id)
GROUP BY c.city
ORDER BY customers DESC, c.city;

-- New customers by month: sign-ups (accounts created) and first-time buyers (first order) per month
WITH signups AS (
    SELECT date_trunc('month', created_at::DATE) AS month, count(*) AS signups  -- the session time zone is IST
    FROM read_parquet('data/lake/processed/customers/**/*.parquet')
    GROUP BY 1
), first_buyers AS (
    SELECT date_trunc('month', first_order_date) AS month, count(*) AS first_time_buyers
    FROM read_parquet('data/lake/analytics/customer-analysis/**/*.parquet')
    GROUP BY 1
)
SELECT strftime(month, '%Y-%m') AS month, coalesce(signups, 0) AS signups, coalesce(first_time_buyers, 0) AS first_time_buyers
FROM signups FULL JOIN first_buyers USING (month)
ORDER BY month;

-- Average order value by city: how much an order is worth, by the customer's city
SELECT city,
       count(DISTINCT order_id)                                  AS orders,
       sum(line_total)                                           AS total_revenue,
       round(sum(line_total) / count(DISTINCT order_id), 2)      AS avg_order_value
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')  -- R14
GROUP BY city
ORDER BY avg_order_value DESC;
