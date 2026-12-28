# Question 6: low inventory

Generated 2026-12-28 from the lake's batch `20261228T064511Z-254b0cf8` with DuckDB (`python -m pipeline.query.sample_results`). Amounts are ₹; dates are Indian (IST) dates. Email addresses, if any, are shown as `***@example.com`.

## Question 6: low inventory: every variant and warehouse at or below the reorder threshold (stock_quantity <= 10), with the product's name and category; empty shelves first (may be empty when every shelf is stocked).

From `sql/product_analysis.sql`. Does NOT apply R14 — stock, not revenue

```sql
SELECT product_id, product_name, category, sku, warehouse_id, stock_quantity, stock_level
FROM read_parquet('data/lake/analytics/inventory-status/**/*.parquet')
WHERE stock_quantity <= 10
ORDER BY stock_quantity, product_id, warehouse_id
```

| product_id | product_name | category | sku | warehouse_id | stock_quantity | stock_level |
| --- | --- | --- | --- | --- | --- | --- |
| 106 | AyurRoot Onion Hand Wash | Personal Care | RH-S0044-01 | WH-001 | 7 | LOW |
| 137 | Bean Bazaar Tulsi Green Tea | Beverages | RH-S0075-02 | WH-001 | 10 | LOW |
