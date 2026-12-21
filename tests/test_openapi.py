import json

from fastapi.testclient import TestClient

from app.main import app
from scripts.export_openapi import PATH, render

client = TestClient(app)
spec = app.openapi()


def test_committed_spec_is_up_to_date():
    assert PATH.read_text() == render(), "run `uv run python -m scripts.export_openapi`"


def test_served_spec_matches_committed():
    assert client.get("/openapi.json").json() == json.loads(PATH.read_text())


def test_responses_are_typed():
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            ok = op["responses"]["200"]["content"]["application/json"]["schema"]
            assert "$ref" in ok, f"{method.upper()} {path}: untyped 200 response"
            for status, resp in op["responses"].items():
                if status != "200":
                    schema = resp["content"]["application/json"]["schema"]
                    assert schema == {"$ref": "#/components/schemas/ErrorResponse"}, (path, status)


def test_version_comes_from_pyproject():
    import tomllib
    with open(PATH.parent / "pyproject.toml", "rb") as f:
        assert spec["info"]["version"] == tomllib.load(f)["project"]["version"]


def test_validation_error_shape():
    r = client.post("/api/v1/mrz/parse", json={})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["error"] == "validation_error"
    assert detail["errors"][0]["loc"] == ["body", "lines"]


def test_parse_matches_schema_for_every_format():
    from tests.test_parser import MRVA, MRVB, TD1, TD2, TD3
    for lines, fmt in [(TD1, "TD1"), (TD2, "TD2"), (TD3, "TD3"), (MRVA, "MRVA"), (MRVB, "MRVB")]:
        r = client.post("/api/v1/mrz/parse", json={"lines": lines})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["format"] == fmt and body["valid"]
        assert None not in body["checks"].values()  # unset optional checks are omitted
