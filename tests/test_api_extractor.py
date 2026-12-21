import json
import socket
import threading
import time

import pytest
import uvicorn

from ingestion import api_extractor, mock_api
from ingestion.api_extractor import TransientAPIError, fetch_all_products, fetch_page


@pytest.fixture()
def server(tmp_path, monkeypatch):
    products = [{"product_id": i, "product_name": f"p{i}"} for i in range(1, 26)]
    f = tmp_path / "products.json"
    f.write_text(json.dumps(products))
    monkeypatch.setenv("PRODUCTS_FILE", str(f))
    mock_api._counter["n"] = 0
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    srv = uvicorn.Server(uvicorn.Config(mock_api.app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    t.join(timeout=5)


def test_pagination(server):
    items = fetch_all_products(server, page_size=10)
    assert [i["product_id"] for i in items] == list(range(1, 26))


def test_retry_on_transient_failure(server, monkeypatch):
    monkeypatch.setenv("MOCK_API_FAIL_EVERY", "2")  # every 2nd request returns 503
    items = fetch_all_products(server, page_size=10, attempts=4, base_delay=0.01)
    assert len(items) == 25


def test_gives_up_after_retries(server, monkeypatch):
    monkeypatch.setenv("MOCK_API_FAIL_EVERY", "1")
    with pytest.raises(TransientAPIError):
        fetch_page(server, 1, 10, attempts=2, base_delay=0.01)


def test_4xx_not_retried(server):
    import requests
    with pytest.raises(requests.HTTPError):
        fetch_page(server, 0, 10, attempts=3, base_delay=0.01)  # page=0 -> 422


def test_main_missing_config(monkeypatch):
    monkeypatch.delenv("API_BASE_URL", raising=False)
    monkeypatch.setattr(api_extractor, "load_env", lambda: None)
    assert api_extractor.main([]) == 2
