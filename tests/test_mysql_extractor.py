import csv

from ingestion import mysql_extractor
from ingestion.mysql_extractor import extract_orders


class FakeCursor:
    description = [("order_id",), ("customer_id",)]

    def __init__(self, rows):
        self.rows = list(rows)

    def execute(self, sql):
        assert "FROM orders" in sql

    def fetchmany(self, n):
        out, self.rows = self.rows[:n], self.rows[n:]
        return out

    def close(self):
        pass


class FakeConn:
    def __init__(self, rows):
        self.rows, self.closed = rows, False

    def cursor(self):
        return FakeCursor(self.rows)

    def close(self):
        self.closed = True


class FakePool:
    def __init__(self, rows, fail_first=0):
        self.conn, self.fail = FakeConn(rows), fail_first

    def get_connection(self):
        if self.fail:
            self.fail -= 1
            raise ConnectionError("pool busy")
        return self.conn


def test_extract_writes_csv_and_releases_connection(tmp_path):
    pool = FakePool([(i, i * 2) for i in range(1, 2506)])
    out = tmp_path / "o" / "orders.csv"
    n = extract_orders(pool, out, batch_size=1000)
    assert n == 2505 and pool.conn.closed
    rows = list(csv.reader(out.open()))
    assert rows[0] == ["order_id", "customer_id"] and len(rows) == 2506


def test_retries_getting_connection(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    pool = FakePool([(1, 1)], fail_first=2)
    assert extract_orders(pool, tmp_path / "o.csv") == 1


def test_main_missing_config(monkeypatch):
    for k in ["MYSQL_HOST", "MYSQL_PORT", "MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD"]:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(mysql_extractor, "load_env", lambda: None)
    assert mysql_extractor.main([]) == 2
