-- ═══════════════════════════════════════════════════════
-- Revenue Rule (R14): Revenue includes only orders with
-- status IN ('PLACED', 'SHIPPED', 'DELIVERED').
-- CANCELLED and RETURNED orders are excluded.
-- Queries that compute revenue MUST apply this filter.
-- See: pipeline/common/revenue.py
-- ═══════════════════════════════════════════════════════
-- Payment analysis (phases B8, B9): question 4. Run with:
--   docker compose run --rm -T pipeline python -m pipeline.query --file sql/payment_analysis.sql
-- Payments are attempts to pay for an order; they are not revenue, so R14 does not apply to them.
-- Amounts are ₹; dates are Indian (IST) dates.

-- Question 4: payment failure percentage overall: of all payment attempts, how many failed.
-- Does NOT apply R14 — payments, not revenue: every attempt counts
-- Sample: payment_failure_rates
SELECT sum(total_count)                                                   AS payments,
       sum(failed_count)                                                  AS failed,
       round(100.0 * sum(failed_count) / nullif(sum(total_count), 0), 2)  AS failure_rate_pct,
       round(100.0 * sum(successful_count) / nullif(sum(total_count), 0), 2) AS success_rate_pct
FROM read_parquet('data/lake/analytics/payment-method-summary/**/*.parquet');

-- Question 4: payment failure percentage by method: how often each way of paying fails.
-- Does NOT apply R14 — payments, not revenue: every attempt counts
-- Sample: payment_failure_rates
SELECT payment_method,
       total_count,
       failed_count,
       CASE WHEN total_count > 0 THEN round(100.0 * failed_count / total_count, 2) END AS failure_rate_pct,
       round(100 * success_rate, 2)                                                    AS success_rate_pct
FROM read_parquet('data/lake/analytics/payment-method-summary/**/*.parquet')
ORDER BY failure_rate_pct DESC NULLS LAST, payment_method;

-- Question 4: daily payment success rate trend: the share of payments that succeeded each day.
-- Does NOT apply R14 — payments, not revenue
SELECT payment_date,
       sum(total_payments)                                                      AS payments,
       sum(successful_count)                                                    AS successful,
       round(100.0 * sum(successful_count) / nullif(sum(total_payments), 0), 2) AS success_rate_pct
FROM read_parquet('data/lake/analytics/payment-analysis/**/*.parquet')
GROUP BY payment_date
ORDER BY payment_date;

-- Question 4: average payment amount by method (every attempt).
-- Does NOT apply R14 — payments, not revenue
SELECT payment_method, total_count, total_amount, avg_amount
FROM read_parquet('data/lake/analytics/payment-method-summary/**/*.parquet')
WHERE total_count > 0
ORDER BY avg_amount DESC, payment_method;

-- Question 4: refund rate by month: the share of payments refunded each month. The partition
-- columns year and month make a filter on them read only the months asked for.
-- Does NOT apply R14 — payments, not revenue
SELECT year, month,
       sum(total_payments)                                                    AS payments,
       sum(refunded_count)                                                    AS refunded,
       round(100.0 * sum(refunded_count) / nullif(sum(total_payments), 0), 2) AS refund_rate_pct
FROM read_parquet('data/lake/analytics/payment-analysis/**/*.parquet')
GROUP BY year, month
ORDER BY year, month;
