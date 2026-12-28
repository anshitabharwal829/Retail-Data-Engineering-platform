# Question 7: month-over-month growth

Generated 2026-12-28 from the lake's batch `20261228T064511Z-254b0cf8` with DuckDB (`python -m pipeline.query.sample_results`). Amounts are ₹; dates are Indian (IST) dates. Email addresses, if any, are shown as `***@example.com`.

## Question 7: month-over-month growth computed from daily-sales: add up each month's days, then compare each month with the one before (NULL for the first month). It must equal monthly-sales' revenue_growth_pct, shown beside it.

From `sql/revenue_analysis.sql`. Applies R14 (daily-sales applied it)

```sql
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
ORDER BY m.sale_year, m.sale_month
```

| sale_year | sale_month | total_revenue | previous_month_revenue | growth_pct_from_daily | growth_pct_from_monthly_sales |
| --- | --- | --- | --- | --- | --- |
| 2026 | 9 | 1,552,166.25 | NULL | NULL | NULL |
| 2026 | 10 | 7,122,504.40 | 1,552,166.25 | 358.88 | 358.88 |
| 2026 | 11 | 8,461,310.54 | 7,122,504.40 | 18.8 | 18.8 |
| 2026 | 12 | 4,120,129.33 | 8,461,310.54 | -51.31 | -51.31 |
