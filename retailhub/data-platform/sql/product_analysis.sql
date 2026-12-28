-- ═══════════════════════════════════════════════════════
-- Revenue Rule (R14): Revenue includes only orders with
-- status IN ('PLACED', 'SHIPPED', 'DELIVERED').
-- CANCELLED and RETURNED orders are excluded.
-- Queries that compute revenue MUST apply this filter.
-- See: pipeline/common/revenue.py
-- ═══════════════════════════════════════════════════════
-- Product and inventory analysis (phases B8, B9): questions 2 and 6. Run with:
--   docker compose run --rm -T pipeline python -m pipeline.query --file sql/product_analysis.sql
-- Amounts are ₹.

-- Question 2: top 10 products by revenue: the products that bring in the most money.
-- Applies R14 (product-performance applied it)
-- Sample: top_products
SELECT product_id, product_name, category, total_revenue, total_quantity_sold, order_count
FROM read_parquet('data/lake/analytics/product-performance/**/*.parquet')
ORDER BY total_revenue DESC, product_id
LIMIT 10;

-- Question 2: top 10 products by quantity sold: the products that sell the most units.
-- Applies R14 (product-performance applied it)
-- Sample: top_products
SELECT product_id, product_name, category, total_quantity_sold, total_revenue, avg_unit_price
FROM read_parquet('data/lake/analytics/product-performance/**/*.parquet')
ORDER BY total_quantity_sold DESC, product_id
LIMIT 10;

-- Question 2: top categories, by revenue and by units: per category, how many products sold,
-- revenue, units, and its share of all revenue.
-- Applies R14 (product-performance applied it)
-- Sample: top_products
SELECT category,
       count(*)                                                          AS products_sold,
       sum(total_revenue)                                                AS total_revenue,
       sum(total_quantity_sold)                                          AS items_sold,
       round(100 * sum(total_revenue) / sum(sum(total_revenue)) OVER (), 2) AS revenue_share_pct,
       rank() OVER (ORDER BY sum(total_quantity_sold) DESC)              AS rank_by_units
FROM read_parquet('data/lake/analytics/product-performance/**/*.parquet')
GROUP BY category
ORDER BY total_revenue DESC, category;

-- Question 2: products with no sales: products in the catalogue that no PLACED, SHIPPED or
-- DELIVERED order line contains (may be empty: in the current data every product has sold).
-- Applies R14 (a product whose only orders were cancelled counts as unsold)
SELECT p.product_id, p.product_name, p.category, p.price, p.active
FROM read_parquet('data/lake/analytics/star-schema/dim_product/**/*.parquet') AS p
ANTI JOIN read_parquet('data/lake/analytics/product-performance/**/*.parquet') AS s USING (product_id)
WHERE p.product_key <> -1  -- not the Unknown member
ORDER BY p.product_id;

-- Question 6: low inventory: every variant and warehouse at or below the reorder threshold
-- (stock_quantity <= 10), with the product's name and category; empty shelves first (may be empty
-- when every shelf is stocked).
-- Does NOT apply R14 — stock, not revenue
-- Sample: low_inventory
SELECT product_id, product_name, category, sku, warehouse_id, stock_quantity, stock_level
FROM read_parquet('data/lake/analytics/inventory-status/**/*.parquet')
WHERE stock_quantity <= 10
ORDER BY stock_quantity, product_id, warehouse_id;
