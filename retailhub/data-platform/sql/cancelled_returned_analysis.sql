-- ═══════════════════════════════════════════════════════
-- Revenue Rule (R14): Revenue includes only orders with
-- status IN ('PLACED', 'SHIPPED', 'DELIVERED').
-- CANCELLED and RETURNED orders are excluded.
-- Queries that compute revenue MUST apply this filter.
-- See: pipeline/common/revenue.py
-- ═══════════════════════════════════════════════════════
-- Question 5: Cancelled and returned orders (phase B9). Run with:
--   docker compose run --rm -T pipeline python -m pipeline.query --file sql/cancelled_returned_analysis.sql
-- NOTE: Does NOT apply the revenue rule — this query is specifically about
-- the orders the revenue rule excludes. "Lost revenue" is the line_total (₹) of CANCELLED and
-- RETURNED order lines: money the shop would have had. Revenue (R14) + lost revenue = the
-- line_total of every order line. Dates are Indian (IST) dates.

-- Question 5: count and percentage of orders by status, with the order lines' value.
-- Does NOT apply R14 — intentionally includes all statuses
-- Sample: cancelled_returned
SELECT order_status,
       count(DISTINCT order_id)                                                   AS orders,
       round(100.0 * count(DISTINCT order_id) / sum(count(DISTINCT order_id)) OVER (), 2) AS orders_pct,
       sum(line_total)                                                            AS line_total,
       order_status IN ('PLACED', 'SHIPPED', 'DELIVERED')                         AS counts_as_revenue
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
GROUP BY order_status
ORDER BY orders DESC, order_status;

-- Question 5: lost revenue by status (CANCELLED vs RETURNED), and as a share of all order value.
-- Does NOT apply R14 — intentionally includes all statuses
-- Sample: cancelled_returned
SELECT order_status,
       count(DISTINCT order_id)                                AS orders,
       sum(line_total)                                         AS lost_revenue,
       round(100.0 * sum(line_total) / (SELECT sum(line_total)
             FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')), 2) AS pct_of_all_order_value
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status IN ('CANCELLED', 'RETURNED')
GROUP BY order_status
ORDER BY order_status;

-- Question 5: cancellation and return rate by month (of all orders placed that month).
-- Does NOT apply R14 — intentionally includes all statuses
-- Sample: cancelled_returned
SELECT order_year AS year, order_month AS month,
       count(DISTINCT order_id)                                                       AS orders,
       count(DISTINCT order_id) FILTER (WHERE order_status = 'CANCELLED')             AS cancelled,
       count(DISTINCT order_id) FILTER (WHERE order_status = 'RETURNED')              AS returned,
       round(100.0 * count(DISTINCT order_id) FILTER (WHERE order_status = 'CANCELLED') / count(DISTINCT order_id), 2) AS cancel_rate_pct,
       round(100.0 * count(DISTINCT order_id) FILTER (WHERE order_status = 'RETURNED') / count(DISTINCT order_id), 2)  AS return_rate_pct
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
GROUP BY ALL
ORDER BY year, month;

-- Question 5: top 10 products by cancellation count (orders cancelled that contained the product).
-- Does NOT apply R14 — intentionally includes all statuses
-- Sample: cancelled_returned
SELECT product_id, product_name, category,
       count(DISTINCT order_id)  AS cancelled_orders,
       sum(quantity)             AS cancelled_units,
       sum(line_total)           AS cancelled_value
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
WHERE order_status = 'CANCELLED'
GROUP BY ALL
ORDER BY cancelled_orders DESC, cancelled_value DESC, product_id
LIMIT 10;

-- Question 5: top 10 cities by return rate (returned orders out of all orders from the city).
-- Does NOT apply R14 — intentionally includes all statuses
-- Sample: cancelled_returned
SELECT city,
       count(DISTINCT order_id)                                                    AS orders,
       count(DISTINCT order_id) FILTER (WHERE order_status = 'RETURNED')           AS returned,
       round(100.0 * count(DISTINCT order_id) FILTER (WHERE order_status = 'RETURNED') / count(DISTINCT order_id), 2) AS return_rate_pct,
       sum(line_total) FILTER (WHERE order_status = 'RETURNED')                    AS returned_value
FROM read_parquet('data/lake/analytics/enriched-orders/**/*.parquet')
GROUP BY city
ORDER BY return_rate_pct DESC, orders DESC, city
LIMIT 10;
