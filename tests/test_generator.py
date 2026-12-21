from collections import Counter

from datasets.generate_data import ORPHAN_ID, GenConfig, generate, write_all


def cfg(**kw):
    base = dict(customers=200, products=50, orders=1000, dirty_rate=0.1, seed=7)
    base.update(kw)
    return GenConfig(**base)


def test_reproducible():
    assert generate(cfg()) == generate(cfg())
    assert generate(cfg()) != generate(cfg(seed=8))


def test_sizes():
    d = generate(cfg())
    assert len(d["customers"]) == 200 and len(d["products"]) == 50
    assert len({o["order_id"] for o in d["orders"]}) == 1000


def test_ids_consistent_when_clean():
    d = generate(cfg(dirty_rate=0.0))
    cust = {c["customer_id"] for c in d["customers"]}
    prod = {p["product_id"] for p in d["products"]}
    orders = {o["order_id"] for o in d["orders"]}
    assert len(d["orders"]) == 1000  # no duplicates
    assert all(o["customer_id"] in cust and o["product_id"] in prod for o in d["orders"])
    assert all(p["order_id"] in orders for p in d["payments"])
    assert all(i["product_id"] in prod for i in d["inventory"])
    assert all(o["order_amount"] is not None for o in d["orders"])
    assert not any(c["city"].islower() or c["city"].isupper() for c in d["customers"])


def test_dirty_data_present():
    d = generate(cfg())
    counts = Counter(o["order_id"] for o in d["orders"])
    assert any(n > 1 for n in counts.values())                    # duplicate order IDs
    assert any(o["order_amount"] is None for o in d["orders"])    # NULL amounts
    assert any(o["customer_id"] >= ORPHAN_ID for o in d["orders"])  # orphan customer
    assert any(o["product_id"] >= ORPHAN_ID for o in d["orders"])   # orphan product
    ok = [o for o in d["orders"] if o["order_timestamp"][:2] == "20" and "-13-" not in o["order_timestamp"]]
    assert len(ok) < len(d["orders"])                             # bad dates
    cities = [c["city"] for c in d["customers"]]
    assert any(c.islower() for c in cities) and any(c.isupper() for c in cities)  # casing variants
    cust_orders = {o["order_id"] for o in d["orders"]}
    assert any(p["order_id"] not in cust_orders for p in d["payments"])  # orphan payments


def test_dirty_rate_configurable():
    low = generate(cfg(dirty_rate=0.01))
    high = generate(cfg(dirty_rate=0.3))
    nulls = lambda d: sum(o["order_amount"] is None for o in d["orders"])  # noqa: E731
    assert nulls(high) > nulls(low)


def test_invalid_config():
    import pytest
    with pytest.raises(ValueError):
        generate(cfg(dirty_rate=2))
    with pytest.raises(ValueError):
        generate(cfg(orders=0))


def test_write_all(tmp_path):
    write_all(generate(cfg(orders=100)), tmp_path)
    for f in ["customers/customers.csv", "payments/payments.csv", "inventory/inventory.csv",
              "products/products.json", "website-events/events.jsonl", "mysql_seed.sql"]:
        assert (tmp_path / f).stat().st_size > 0


def test_countries_and_multi_year_history():
    from datasets.generate_data import COUNTRIES
    d = generate(cfg(dirty_rate=0.0, orders=2000))
    assert {c["country"] for c in d["customers"]} <= set(COUNTRIES)
    assert len({c["country"] for c in d["customers"]}) == len(COUNTRIES)
    years = {o["order_timestamp"][:4] for o in d["orders"]}
    assert years == {"2024", "2025", "2026"}
    one = generate(cfg(dirty_rate=0.0, years=1, start_year=2023))
    assert {o["order_timestamp"][:4] for o in one["orders"]} == {"2023"}
