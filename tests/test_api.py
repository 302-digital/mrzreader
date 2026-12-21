import base64
import io
import shutil

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.main import app
from app.mrz.parser import check_digit

client = TestClient(app)
needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")


def make_td3(surname="IVANOV", given="IVAN", number="7512345678", dob="850315", exp="300101"):
    l1 = f"P<RUS{surname}<<{given}".ljust(44, "<")
    doc = number[:9]
    l2 = doc + check_digit(doc) + "RUS" + dob + check_digit(dob) + "M" + exp + check_digit(exp)
    pn = "<" * 14
    l2 += pn + check_digit(pn)
    l2 += check_digit(l2[0:10] + l2[13:20] + l2[21:43])
    return [l1, l2]


def render_document(lines, rotate=0) -> bytes:
    """Synthetic passport page: text header and MRZ at the bottom."""
    w, h = 1400, 1000
    img = Image.new("L", (w, h), 235)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("DejaVuSansMono.ttf", 40)
    small = ImageFont.truetype("DejaVuSans.ttf", 32)
    d.rectangle((60, 120, 360, 520), fill=180)  # "photo"
    for i, t in enumerate(["PASSPORT", "Surname: IVANOV", "Given names: IVAN", "Date of birth: 15.03.1985"]):
        d.text((420, 130 + i * 70), t, fill=40, font=small)
    for i, line in enumerate(lines):
        d.text((50, 780 + i * 70), line, fill=10, font=font)
    img = img.rotate(rotate, expand=True, fillcolor=235)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def test_parse_endpoint():
    r = client.post("/api/v1/mrz/parse", json={"lines": make_td3()})
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] and body["fields"]["surname"] == "IVANOV"


def test_parse_endpoint_bad():
    r = client.post("/api/v1/mrz/parse", json={"lines": ["XX", "YY"]})
    assert r.status_code == 422


def test_bad_image():
    r = client.post("/api/v1/mrz/recognize", files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 400
    assert r.json()["detail"]["error"] == "bad_image"


@needs_tesseract
def test_health():
    assert client.get("/health").json()["status"] == "ok"


@needs_tesseract
@pytest.mark.parametrize("rotate", [0, 180])
def test_recognize_upload(rotate):
    lines = make_td3()
    r = client.post("/api/v1/mrz/recognize",
                    files={"file": ("p.jpg", render_document(lines, rotate), "image/jpeg")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["valid"], body
    assert body["lines"] == lines
    assert body["fields"]["document_number"] == "751234567"
    assert body["fields"]["birth_date"] == "1985-03-15"
    assert body["meta"]["rotation"] == rotate


@needs_tesseract
def test_recognize_base64():
    data = base64.b64encode(render_document(make_td3(surname="PETROVA", given="ANNA"))).decode()
    r = client.post("/api/v1/mrz/recognize/base64", json={"image": "data:image/jpeg;base64," + data})
    assert r.status_code == 200, r.text
    assert r.json()["fields"]["surname"] == "PETROVA"


@needs_tesseract
def test_no_mrz():
    img = Image.new("L", (800, 600), 255)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    r = client.post("/api/v1/mrz/recognize", files={"file": ("e.png", buf.getvalue(), "image/png")})
    assert r.status_code == 422
    assert r.json()["detail"]["error"] == "mrz_not_found"


@needs_tesseract
def test_recognition_writes_nothing_to_disk(tmp_path, monkeypatch):
    """The image and the read MRZ must never touch the file system."""
    import os
    import tempfile

    scratch = tmp_path / "tmp"
    scratch.mkdir()
    monkeypatch.setenv("TMPDIR", str(scratch))
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    monkeypatch.chdir(tmp_path)
    system_tmp_before = set(os.listdir("/tmp"))

    image = render_document(make_td3())
    r = client.post("/api/v1/mrz/recognize", files={"file": ("p.jpg", image, "image/jpeg")})
    assert r.status_code == 200 and r.json()["valid"]

    assert list(scratch.iterdir()) == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["tmp"]
    assert set(os.listdir("/tmp")) - system_tmp_before == set()


def test_ocr_failure_is_503(monkeypatch):
    from app.mrz import recognizer

    monkeypatch.setattr(recognizer, "TESS_CMD", "/nonexistent/tesseract")
    r = client.post("/api/v1/mrz/recognize",
                    files={"file": ("p.png", _blank_png(), "image/png")})
    assert r.status_code == 503
    assert r.json()["detail"]["error"] == "tesseract_unavailable"
    assert client.get("/health").status_code == 503


def _blank_png() -> bytes:
    img = Image.new("L", (400, 300), 255)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
