import json

import httpx
import pytest

from pipeline.ingestion.api_extractor import extract


def shop_api(pages: list[list[dict]], fail_first: int = 0):
    """A fake catalogue API with cursor pagination; the first `fail_first` calls return 503."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= fail_first:
            return httpx.Response(503, json={"detail": "busy"})
        page = int(request.url.params.get("cursor", "0"))
        cursor = str(page + 1) if page + 1 < len(pages) else None
        return httpx.Response(200, json={"items": pages[page], "next_cursor": cursor, "brands": []})

    return httpx.Client(base_url="http://shop", transport=httpx.MockTransport(handler)), calls


def test_pages_are_followed_and_landed_as_returned(tmp_path, log):
    items = [[{"id": 1, "price": "239.00"}, {"id": 2, "price": "99.00"}], [{"id": 3, "price": "10.00"}]]
    client, calls = shop_api(items)
    target, rows, pages = extract(client, tmp_path, log)
    assert (rows, pages, calls["n"]) == (3, 2, 2)
    assert json.loads(target.read_text()) == items[0] + items[1]
    assert target.parent.parent.parent.name == "products_api"
    assert json.loads((target.parent / "_manifest.json").read_text())["rows"] == 3


def test_server_errors_are_retried(tmp_path, log, no_sleep):
    client, calls = shop_api([[{"id": 1}]], fail_first=2)
    _, rows, _ = extract(client, tmp_path, log, sleep=no_sleep.append)
    assert rows == 1 and calls["n"] == 3 and no_sleep == [1.0, 2.0]


def test_client_errors_are_not(tmp_path, log, no_sleep):
    client = httpx.Client(base_url="http://shop", transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with pytest.raises(httpx.HTTPStatusError):
        extract(client, tmp_path, log, sleep=no_sleep.append)
    assert no_sleep == []
