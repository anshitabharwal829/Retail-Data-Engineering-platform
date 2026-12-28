# Question 4: payment failure percentage

Generated 2026-12-28 from the lake's batch `20261228T064511Z-254b0cf8` with DuckDB (`python -m pipeline.query.sample_results`). Amounts are ₹; dates are Indian (IST) dates. Email addresses, if any, are shown as `***@example.com`.

## Question 4: payment failure percentage overall: of all payment attempts, how many failed.

From `sql/payment_analysis.sql`. Does NOT apply R14 — payments, not revenue: every attempt counts

```sql
SELECT sum(total_count)                                                   AS payments,
       sum(failed_count)                                                  AS failed,
       round(100.0 * sum(failed_count) / nullif(sum(total_count), 0), 2)  AS failure_rate_pct,
       round(100.0 * sum(successful_count) / nullif(sum(total_count), 0), 2) AS success_rate_pct
FROM read_parquet('data/lake/analytics/payment-method-summary/**/*.parquet')
```

| payments | failed | failure_rate_pct | success_rate_pct |
| --- | --- | --- | --- |
| 13,512 | 168 | 1.24 | 91.73 |

## Question 4: payment failure percentage by method: how often each way of paying fails.

From `sql/payment_analysis.sql`. Does NOT apply R14 — payments, not revenue: every attempt counts

```sql
SELECT payment_method,
       total_count,
       failed_count,
       CASE WHEN total_count > 0 THEN round(100.0 * failed_count / total_count, 2) END AS failure_rate_pct,
       round(100 * success_rate, 2)                                                    AS success_rate_pct
FROM read_parquet('data/lake/analytics/payment-method-summary/**/*.parquet')
ORDER BY failure_rate_pct DESC NULLS LAST, payment_method
```

| payment_method | total_count | failed_count | failure_rate_pct | success_rate_pct |
| --- | --- | --- | --- | --- |
| CARD | 2847 | 168 | 5.9 | 90.73 |
| COD | 5452 | 0 | 0.0 | 87.78 |
| UPI | 5004 | 0 | 0.0 | 96.44 |
| WALLET | 209 | 0 | 0.0 | 95.22 |
