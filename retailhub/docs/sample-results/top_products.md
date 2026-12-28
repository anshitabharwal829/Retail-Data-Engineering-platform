# Question 2: top products and categories

Generated 2026-12-28 from the lake's batch `20261228T064511Z-254b0cf8` with DuckDB (`python -m pipeline.query.sample_results`). Amounts are ₹; dates are Indian (IST) dates. Email addresses, if any, are shown as `***@example.com`.

## Question 2: top 10 products by revenue: the products that bring in the most money.

From `sql/product_analysis.sql`. Applies R14 (product-performance applied it)

```sql
SELECT product_id, product_name, category, total_revenue, total_quantity_sold, order_count
FROM read_parquet('data/lake/analytics/product-performance/**/*.parquet')
ORDER BY total_revenue DESC, product_id
LIMIT 10
```

| product_id | product_name | category | total_revenue | total_quantity_sold | order_count |
| --- | --- | --- | --- | --- | --- |
| 136 | Rangoli Printed Dupatta | Women | 1,852,032.46 | 4670 | 3695 |
| 7 | Pixelon 14-inch Laptop | Computing | 1,185,221.15 | 24 | 20 |
| 44 | Wooden Stacking Blocks | Building Sets | 977,725.84 | 1796 | 1482 |
| 158 | The Spice Atlas: Biography | Non-fiction | 955,477.33 | 1519 | 1207 |
| 98 | UrbanThread Floral Kurta Set | Women | 768,086.36 | 294 | 243 |
| 137 | Bean Bazaar Tulsi Green Tea | Beverages | 728,869.37 | 1137 | 918 |
| 114 | Voltix Lite Smartphone | Mobiles | 723,712.68 | 24 | 21 |
| 115 | Akhada Home Foam Roller | Fitness | 622,544.96 | 917 | 745 |
| 1 | Voltix Nova 5G Smartphone | Mobiles | 574,139.57 | 28 | 24 |
| 22 | Pressure Cooker | Cookware | 511,818.12 | 164 | 134 |

## Question 2: top 10 products by quantity sold: the products that sell the most units.

From `sql/product_analysis.sql`. Applies R14 (product-performance applied it)

```sql
SELECT product_id, product_name, category, total_quantity_sold, total_revenue, avg_unit_price
FROM read_parquet('data/lake/analytics/product-performance/**/*.parquet')
ORDER BY total_quantity_sold DESC, product_id
LIMIT 10
```

| product_id | product_name | category | total_quantity_sold | total_revenue | avg_unit_price |
| --- | --- | --- | --- | --- | --- |
| 136 | Rangoli Printed Dupatta | Women | 4670 | 1,852,032.46 | 399.00 |
| 44 | Wooden Stacking Blocks | Building Sets | 1796 | 977,725.84 | 549.00 |
| 158 | The Spice Atlas: Biography | Non-fiction | 1519 | 955,477.33 | 643.55 |
| 137 | Bean Bazaar Tulsi Green Tea | Beverages | 1137 | 728,869.37 | 651.98 |
| 115 | Akhada Home Foam Roller | Fitness | 917 | 622,544.96 | 683.07 |
| 193 | Khadiwala Comfort Track Pants | Men | 669 | 463,341.67 | 699.00 |
| 105 | Pachisi Travel Trivia Game | Board Games | 506 | 351,554.76 | 699.00 |
| 65 | Kesar Glow Long Wear Liquid Lipstick | Makeup | 494 | 235,591.41 | 481.15 |
| 72 | FitDesi Pro Gym Gloves | Fitness | 480 | 142,720.23 | 299.00 |
| 109 | Neem Naturals Neem Shampoo | Personal Care | 391 | 98,200.86 | 252.66 |

## Question 2: top categories, by revenue and by units: per category, how many products sold, revenue, units, and its share of all revenue.

From `sql/product_analysis.sql`. Applies R14 (product-performance applied it)

```sql
SELECT category,
       count(*)                                                          AS products_sold,
       sum(total_revenue)                                                AS total_revenue,
       sum(total_quantity_sold)                                          AS items_sold,
       round(100 * sum(total_revenue) / sum(sum(total_revenue)) OVER (), 2) AS revenue_share_pct,
       rank() OVER (ORDER BY sum(total_quantity_sold) DESC)              AS rank_by_units
FROM read_parquet('data/lake/analytics/product-performance/**/*.parquet')
GROUP BY category
ORDER BY total_revenue DESC, category
```

| category | products_sold | total_revenue | items_sold | revenue_share_pct | rank_by_units |
| --- | --- | --- | --- | --- | --- |
| Women | 6 | 2,963,258.07 | 5116 | 13.94 | 1 |
| Building Sets | 11 | 2,145,656.10 | 2469 | 10.09 | 2 |
| Computing | 12 | 2,094,510.30 | 497 | 9.85 | 14 |
| Mobiles | 7 | 1,885,560.37 | 454 | 8.87 | 16 |
| Cookware | 13 | 1,622,202.13 | 882 | 7.63 | 10 |
| Fitness | 14 | 1,330,200.46 | 2055 | 6.26 | 3 |
| Supplements | 13 | 1,297,658.01 | 877 | 6.1 | 11 |
| Beverages | 11 | 1,182,205.12 | 1708 | 5.56 | 4 |
| Men | 8 | 1,096,593.69 | 1277 | 5.16 | 6 |
| Non-fiction | 6 | 1,074,539.47 | 1685 | 5.06 | 5 |
| Board Games | 10 | 846,669.32 | 1001 | 3.98 | 8 |
| Audio | 8 | 689,564.04 | 353 | 3.24 | 17 |
| Outdoor | 9 | 587,044.69 | 299 | 2.76 | 19 |
| Makeup | 9 | 506,427.31 | 1066 | 2.38 | 7 |
| Writing | 15 | 427,009.66 | 778 | 2.01 | 13 |
| Personal Care | 17 | 411,734.28 | 909 | 1.94 | 9 |
| Skincare | 9 | 333,448.78 | 486 | 1.57 | 15 |
| Notebooks | 10 | 307,403.28 | 791 | 1.45 | 12 |
| Decor | 8 | 276,356.87 | 249 | 1.3 | 20 |
| Snacks | 8 | 115,723.71 | 349 | 0.54 | 18 |
| Fiction | 6 | 62,344.86 | 126 | 0.29 | 21 |
