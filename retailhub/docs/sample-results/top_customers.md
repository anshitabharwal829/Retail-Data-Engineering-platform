# Question 3: most frequent customers

Generated 2026-12-28 from the lake's batch `20261228T064511Z-254b0cf8` with DuckDB (`python -m pipeline.query.sample_results`). Amounts are ₹; dates are Indian (IST) dates. Email addresses, if any, are shown as `***@example.com`.

## Question 3: most frequent customers, by number of orders (PLACED, SHIPPED or DELIVERED).

From `sql/customer_analysis.sql`. Applies R14 (customer-analysis applied it: a cancelled order is not counted)

```sql
SELECT customer_id, customer_name, city, order_count, total_revenue, avg_order_value
FROM read_parquet('data/lake/analytics/customer-analysis/**/*.parquet')
ORDER BY order_count DESC, total_revenue DESC, customer_id
LIMIT 10
```

| customer_id | customer_name | city | order_count | total_revenue | avg_order_value |
| --- | --- | --- | --- | --- | --- |
| 139 | Damini Sehgal | Mumbai | 431 | 615,285.77 | 1,427.58 |
| 151 | Benjamin Balakrishnan | Chandigarh | 294 | 579,322.25 | 1,970.48 |
| 97 | Hardik Contractor | Jaipur | 290 | 460,994.93 | 1,589.64 |
| 175 | Ganga Gaba | Bengaluru | 279 | 481,826.49 | 1,726.98 |
| 76 | Yashoda Deshpande | Delhi | 223 | 294,560.16 | 1,320.90 |
| 114 | Indira Tripathi | Chennai | 177 | 431,113.22 | 2,435.67 |
| 194 | Sathvik Natarajan | Shimla | 167 | 267,684.43 | 1,602.90 |
| 195 | Mekhala Khatri | Surat | 138 | 170,393.02 | 1,234.73 |
| 142 | Jeevika Rao | Delhi | 132 | 224,981.20 | 1,704.40 |
| 108 | Bimala Narang | Bengaluru | 132 | 223,630.33 | 1,694.17 |

## Question 3: top 10 customers by total spend: the shop's best customers.

From `sql/customer_analysis.sql`. Applies R14 (customer-analysis applied it)

```sql
SELECT customer_id, customer_name, city, total_revenue, order_count, avg_order_value, first_order_date, last_order_date
FROM read_parquet('data/lake/analytics/customer-analysis/**/*.parquet')
ORDER BY total_revenue DESC, customer_id
LIMIT 10
```

| customer_id | customer_name | city | total_revenue | order_count | avg_order_value | first_order_date | last_order_date |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 139 | Damini Sehgal | Mumbai | 615,285.77 | 431 | 1,427.58 | 2026-09-23 | 2026-12-21 |
| 151 | Benjamin Balakrishnan | Chandigarh | 579,322.25 | 294 | 1,970.48 | 2026-09-23 | 2026-12-21 |
| 175 | Ganga Gaba | Bengaluru | 481,826.49 | 279 | 1,726.98 | 2026-09-23 | 2026-12-22 |
| 97 | Hardik Contractor | Jaipur | 460,994.93 | 290 | 1,589.64 | 2026-09-23 | 2026-12-21 |
| 114 | Indira Tripathi | Chennai | 431,113.22 | 177 | 2,435.67 | 2026-09-23 | 2026-12-20 |
| 76 | Yashoda Deshpande | Delhi | 294,560.16 | 223 | 1,320.90 | 2026-09-23 | 2026-12-21 |
| 194 | Sathvik Natarajan | Shimla | 267,684.43 | 167 | 1,602.90 | 2026-09-28 | 2026-12-22 |
| 137 | Mugdha Sarraf | Chennai | 243,449.30 | 106 | 2,296.69 | 2026-09-23 | 2026-12-20 |
| 153 | Kamala Varma | Chandigarh | 240,900.83 | 106 | 2,272.65 | 2026-09-23 | 2026-12-21 |
| 47 | Anmol Rai | Delhi | 240,027.97 | 122 | 1,967.44 | 2026-09-23 | 2026-12-21 |
