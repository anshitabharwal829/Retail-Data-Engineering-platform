from app.config import settings
from app.security_headers import CSP


def test_security_headers_on_every_response(client):
    response = client.get("/api/v1/health")
    assert response.headers["Content-Security-Policy"] == CSP
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "Strict-Transport-Security" not in response.headers


def test_headers_on_errors_too(client):
    response = client.get("/api/v1/no-such-route")
    assert response.status_code == 404
    assert response.headers["X-Frame-Options"] == "DENY"


def test_docs_page_may_load_swagger_from_its_cdn(client):
    csp = client.get("/docs").headers["Content-Security-Policy"]
    assert "https://cdn.jsdelivr.net" in csp
    assert "frame-ancestors 'none'" in csp


def test_hsts_only_when_enabled(client, monkeypatch):
    monkeypatch.setattr(settings, "enable_hsts", True)
    response = client.get("/api/v1/health")
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"
