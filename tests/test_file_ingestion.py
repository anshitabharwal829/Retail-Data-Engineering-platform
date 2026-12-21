import pytest

from datasets.generate_data import GenConfig, generate, write_all
from ingestion.file_ingestion import profile, read_records


def test_profile_generated_files(tmp_path):
    d = generate(GenConfig(customers=50, products=10, orders=100, seed=1))
    write_all(d, tmp_path)
    cust = profile(read_records(tmp_path / "customers" / "customers.csv"))
    assert cust["rows"] == 50 and "customer_id" in cust["schema"]
    prod = profile(read_records(tmp_path / "products" / "products.json"))
    assert prod["rows"] == 10
    ev = profile(read_records(tmp_path / "website-events" / "events.jsonl"))
    assert ev["rows"] == 200


def test_null_detection():
    rep = profile([{"a": 1, "b": None}, {"a": 2, "b": ""}])
    assert rep["schema"]["b"]["nulls"] == 2


def test_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_records(tmp_path / "nope.csv")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    with pytest.raises(ValueError):
        read_records(bad)
    obj = tmp_path / "obj.json"
    obj.write_text('{"a": 1}')
    with pytest.raises(ValueError):
        read_records(obj)
    (tmp_path / "x.txt").write_text("hi")
    with pytest.raises(ValueError):
        read_records(tmp_path / "x.txt")
