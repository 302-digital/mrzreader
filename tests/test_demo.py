from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_demo_redirects_to_slash():
    r = client.get("/demo", follow_redirects=False)
    assert r.status_code in (301, 302, 307, 308)
    assert r.headers["location"].endswith("demo/")


def test_demo_page_and_assets():
    page = client.get("/demo/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert 'id="guide"' in page.text and 'id="mrzBand"' in page.text
    for asset in ("demo.js", "demo.css"):
        r = client.get(f"/demo/{asset}")
        assert r.status_code == 200, asset


def test_demo_security_headers():
    h = client.get("/demo/").headers
    assert "default-src 'none'" in h["content-security-policy"]
    assert "connect-src 'self'" in h["content-security-policy"]
    assert h["permissions-policy"].startswith("camera=(self)")


def test_demo_uses_only_relative_urls():
    js = client.get("/demo/demo.js").text
    assert "http://" not in js and "https://" not in js
    assert "../api/v1/mrz/recognize" in js


def test_api_responses_are_not_cached():
    r = client.post("/api/v1/mrz/parse", json={"lines": ["XX", "YY"]})
    assert r.headers["cache-control"] == "no-store"


def test_demo_not_in_openapi():
    assert not any(p.startswith("/demo") for p in app.openapi()["paths"])
