-- Payment analysis (phase B8). Run with:
--   docker compose run --rm -T pipeline python -m pipeline.query --file sql/payment_analysis.sql
-- Payments are attempts to pay for an order; they are not revenue (R14 is about order lines).
-- Amounts are ₹; dates are Indian (IST) dates.

-- Payment failure rate by method: how often each way of paying fails
SELECT payment_method,
       total_count,
       failed_count,
       CASE WHEN total_count > 0 THEN round(100.0 * failed_count / total_count, 2) END AS failure_rate_pct,
       round(100 * success_rate, 2)                                                    AS success_rate_pct
FROM read_parquet('data/lake/analytics/payment-method-summary/**/*.parquet')
ORDER BY failure_rate_pct DESC NULLS LAST, payment_method;

-- Daily payment success rate trend: the share of payments that succeeded each day, all methods together
SELECT payment_date,
       sum(total_payments)                                                    AS payments,
       sum(successful_count)                                                  AS successful,
       round(100.0 * sum(successful_count) / nullif(sum(total_payments), 0), 2) AS success_rate_pct
FROM read_parquet('data/lake/analytics/payment-analysis/**/*.parquet')
GROUP BY payment_date
ORDER BY payment_date;

-- Average payment amount by method: how large a payment is, by how it is paid (all attempts)
SELECT payment_method, total_count, total_amount, avg_amount
FROM read_parquet('data/lake/analytics/payment-method-summary/**/*.parquet')
WHERE total_count > 0
ORDER BY avg_amount DESC;

-- Refund rate by month: the share of payments refunded each month (the partition columns year, month
-- make this read only the months asked for when filtered)
SELECT year, month,
       sum(total_payments)                                                    AS payments,
       sum(refunded_count)                                                    AS refunded,
       round(100.0 * sum(refunded_count) / nullif(sum(total_payments), 0), 2) AS refund_rate_pct
FROM read_parquet('data/lake/analytics/payment-analysis/**/*.parquet')
GROUP BY year, month
ORDER BY year, month;
