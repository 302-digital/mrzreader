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
    assert "<mrz-scanner" in page.text and "../widget/mrz-scanner.js" in page.text
    for asset in ("demo.js", "demo.css"):
        r = client.get(f"/demo/{asset}")
        assert r.status_code == 200, asset


def test_demo_security_headers():
    h = client.get("/demo/").headers
    assert "default-src 'none'" in h["content-security-policy"]
    assert "connect-src 'self'" in h["content-security-policy"]
    assert h["permissions-policy"].startswith("camera=(self)")


def test_demo_uses_only_relative_urls():
    for path in ("/demo/demo.js", "/widget/mrz-scanner.js"):
        js = client.get(path).text
        code = "\n".join(line for line in js.splitlines() if not line.lstrip().startswith("//"))
        assert "http://" not in code and "https://" not in code, path


def test_widget_is_loadable_cross_origin():
    r = client.get("/widget/mrz-scanner.js")
    assert r.status_code == 200
    assert "javascript" in r.headers["content-type"]
    assert r.headers["access-control-allow-origin"] == "*"
    assert r.headers["cross-origin-resource-policy"] == "cross-origin"
    assert 'customElements.define("mrz-scanner"' in r.text
    # default endpoint is resolved relative to the script, i.e. this service's API
    assert 'new URL("../api/v1/mrz/recognize", import.meta.url)' in r.text


def test_widget_frameless_mode():
    js = client.get("/widget/mrz-scanner.js").text
    assert ":host([frameless])" in js
    # the template is injected with innerHTML: inline styles would be blocked by the demo CSP
    template = js.split("const TEMPLATE = `", 1)[1].split("`;", 1)[0]
    assert "style=" not in template and "<style" not in template
    assert 'id="frameless"' in client.get("/demo/").text


def test_widget_styles_work_under_strict_csp():
    js = client.get("/widget/mrz-scanner.js").text
    assert "adoptedStyleSheets" in js


def test_api_has_no_cors():
    # the API is meant to be called through the host app's backend, not cross-origin
    r = client.post("/api/v1/mrz/parse", json={"lines": ["XX", "YY"]},
                    headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_api_responses_are_not_cached():
    r = client.post("/api/v1/mrz/parse", json={"lines": ["XX", "YY"]})
    assert r.headers["cache-control"] == "no-store"


def test_demo_not_in_openapi():
    assert not any(p.startswith("/demo") for p in app.openapi()["paths"])


def _locale_keys(js: str) -> dict[str, list[str]]:
    """Top-level keys of each locale in the LOCALES table of the widget."""
    import re

    block = js[js.index("export const LOCALES"):js.index("const RTL")]
    out: dict[str, list[str]] = {}
    current = None
    for line in block.splitlines():
        m = re.match(r"^  (\w+): \{$", line)
        if m:
            current = out.setdefault(m.group(1), [])
            continue
        m = re.match(r"^    (\w+): ", line)
        if m and current is not None:
            current.append(m.group(1))
    return out


def test_widget_locales_are_complete():
    js = client.get("/widget/mrz-scanner.js").text
    keys = _locale_keys(js)
    assert set(keys) == {"en", "ru", "tr", "ar"}
    for lang, k in keys.items():
        assert sorted(k) == sorted(keys["en"]), lang
    assert 'const RTL = new Set(["ar"])' in js


def test_widget_follows_page_language():
    js = client.get("/widget/mrz-scanner.js").text
    assert 'this.closest("[lang]")' in js and "document.documentElement.lang" in js
    assert 'attributeFilter: ["lang"]' in js
    assert 'primary in LOCALES ? primary : "en"' in js
