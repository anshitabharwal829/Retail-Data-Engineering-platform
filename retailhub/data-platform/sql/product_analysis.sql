-- Product analysis (phase B8). Run with:
--   docker compose run --rm -T pipeline python -m pipeline.query --file sql/product_analysis.sql
-- product-performance already applies the revenue rule (R14). Amounts are ₹.

-- Top 10 products by revenue: the products that bring in the most money
SELECT product_id, product_name, category, total_revenue, total_quantity_sold, order_count
FROM read_parquet('data/lake/analytics/product-performance/**/*.parquet')
ORDER BY total_revenue DESC, product_id
LIMIT 10;

-- Top 10 products by quantity sold: the products that sell the most units (often the cheap ones)
SELECT product_id, product_name, category, total_quantity_sold, total_revenue, avg_unit_price
FROM read_parquet('data/lake/analytics/product-performance/**/*.parquet')
ORDER BY total_quantity_sold DESC, product_id
LIMIT 10;

-- Products with no sales: products in the catalogue that no PLACED, SHIPPED or DELIVERED order line
-- contains (may be empty: in the current data every product has sold)
SELECT p.product_id, p.product_name, p.category, p.price, p.active
FROM read_parquet('data/lake/analytics/star-schema/dim_product/**/*.parquet') AS p
ANTI JOIN read_parquet('data/lake/analytics/product-performance/**/*.parquet') AS s USING (product_id)
WHERE p.product_key <> -1  -- not the Unknown member
ORDER BY p.product_id;

-- Category performance comparison: per category, how many products sold, revenue, units, and revenue per product
SELECT category,
       count(*)                                AS products_sold,
       sum(total_revenue)                      AS total_revenue,
       sum(total_quantity_sold)                AS items_sold,
       round(sum(total_revenue) / count(*), 2) AS revenue_per_product,
       round(sum(total_revenue) / sum(total_quantity_sold), 2) AS revenue_per_item
FROM read_parquet('data/lake/analytics/product-performance/**/*.parquet')
GROUP BY category
ORDER BY total_revenue DESC;
