# Data dictionary (Phase 1 generated data)
| Dataset | Format | Columns | Planted dirty data |
|---|---|---|---|
| customers | CSV | customer_id, customer_name, email, city, country, created_at | city casing (delhi/DELHI/Delhi) |
| products | JSON array | product_id, product_name, category, price, active | — |
| orders | MySQL `orders` | order_id, customer_id, product_id, quantity, order_amount, order_status, order_timestamp | duplicate order_id, NULL amount, bad dates, orphan customer/product IDs |
| payments | CSV | payment_id, order_id, payment_method, payment_status, payment_amount, payment_timestamp | NULL amount, bad timestamp, orphan order_id |
| inventory | CSV | product_id, stock_quantity, warehouse_id, updated_at | negative stock |
| website events | JSONL | event_id, user_id, event_type, product_id, event_timestamp | NULL user_id, orphan product_id |

Orphan IDs are >= 9,000,000. Dirty-record rate is set with `--dirty-rate` (default 0.05). Statuses follow the plan lists. `orders.order_timestamp` is VARCHAR so bad dates can be stored.
