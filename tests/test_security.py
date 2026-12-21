"""Hostile inputs and personal data handling.

Decoding untrusted images is the main attack surface of the service, so every malformed
or extreme file must end in a documented 4xx (or a normal answer) quickly, never in a
500 or a hang. Passport data must never reach the logs or be echoed back in errors.
"""
import io
import logging
import shutil
import struct
import time
import zlib

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from tests.test_api import make_td3, render_document

client = TestClient(app)
needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")

ALLOWED = {200, 400, 413, 422}
TIME_LIMIT_S = 30


def _png_header(width: int, height: int) -> bytes:
    """A PNG that declares a size but carries (almost) no pixel data."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(b"\x00" * 16)) + chunk(b"IEND", b""))


def _encode(img: Image.Image, fmt: str, **kw) -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt, **kw)
    return buf.getvalue()


def _cases() -> dict[str, bytes]:
    jpeg = _encode(Image.new("RGB", (640, 480), "white"), "JPEG")
    png = _encode(Image.new("RGB", (640, 480), "white"), "PNG")
    frames = [Image.new("L", (300, 200), v) for v in (0, 128, 255)]
    gif = io.BytesIO()
    frames[0].save(gif, "GIF", save_all=True, append_images=frames[1:])
    tiff = io.BytesIO()
    frames[0].save(tiff, "TIFF", save_all=True, append_images=frames[1:])
    return {
        "random_bytes": bytes(range(256)) * 64,
        "text_as_image": b"<html><script>alert(1)</script></html>",
        "svg": b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>',
        "truncated_jpeg": jpeg[: len(jpeg) // 3],
        "truncated_png": png[: len(png) // 2],
        "jpeg_header_only": jpeg[:20],
        "pixel_bomb_over_2x": _png_header(60_000, 60_000),
        "pixel_bomb_between_1x_2x": _png_header(8_000, 7_000),
        "zero_size_png": _png_header(0, 0),
        "one_pixel": _encode(Image.new("L", (1, 1)), "PNG"),
        "very_wide": _encode(Image.new("L", (20_000, 1), 255), "PNG"),
        "very_tall": _encode(Image.new("L", (1, 20_000), 255), "PNG"),
        "cmyk_jpeg": _encode(Image.new("CMYK", (400, 300)), "JPEG"),
        "rgba_png": _encode(Image.new("RGBA", (400, 300), (0, 0, 0, 0)), "PNG"),
        "16bit_png": _encode(Image.new("I;16", (400, 300)), "PNG"),
        "animated_gif": gif.getvalue(),
        "multipage_tiff": tiff.getvalue(),
        "bmp": _encode(Image.new("RGB", (400, 300)), "BMP"),
        "webp": _encode(Image.new("RGB", (400, 300)), "WEBP"),
    }


CASES = _cases()


@needs_tesseract
@pytest.mark.parametrize("name", sorted(CASES))
def test_hostile_image_is_handled(name):
    started = time.monotonic()
    r = client.post("/api/v1/mrz/recognize", files={"file": (f"{name}.png", CASES[name], "image/png")})
    elapsed = time.monotonic() - started
    assert r.status_code in ALLOWED, (name, r.status_code, r.text[:200])
    assert elapsed < TIME_LIMIT_S, (name, elapsed)
    if r.status_code != 200:
        detail = r.json()["detail"]
        assert set(detail) >= {"error", "message"}, detail


def test_pixel_bombs_are_rejected_before_decoding():
    for name in ("pixel_bomb_over_2x", "pixel_bomb_between_1x_2x"):
        r = client.post("/api/v1/mrz/recognize", files={"file": ("x.png", CASES[name], "image/png")})
        assert r.status_code == 413, (name, r.text)
        assert r.json()["detail"]["error"] == "too_large"


def test_upload_size_limit():
    big = b"\xff\xd8" + b"\x00" * (10 * 1024 * 1024 + 10)
    r = client.post("/api/v1/mrz/recognize", files={"file": ("big.jpg", big, "image/jpeg")})
    assert r.status_code == 413


# ---------- personal data ----------

LINES = make_td3(surname="ZAITSEVA", given="MARINA", number="5299112233")
SECRETS = ["ZAITSEVA", "MARINA", "529911223", LINES[0], LINES[1]]


@pytest.fixture
def captured_logs(caplog):
    caplog.set_level(logging.DEBUG)
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "fastapi", "app"):
        logging.getLogger(name).setLevel(logging.DEBUG)
    return caplog


def _assert_no_secrets(text: str, where: str):
    for s in SECRETS:
        assert s not in text, f"{s!r} leaked into {where}"


@needs_tesseract
def test_recognition_does_not_log_passport_data(captured_logs, capsys):
    r = client.post("/api/v1/mrz/recognize",
                    files={"file": ("p.jpg", render_document(LINES), "image/jpeg")})
    assert r.status_code == 200 and r.json()["fields"]["surname"] == "ZAITSEVA"
    r = client.post("/api/v1/mrz/parse", json={"lines": LINES})
    assert r.status_code == 200
    out = capsys.readouterr()
    _assert_no_secrets(captured_logs.text, "logs")
    _assert_no_secrets(out.out + out.err, "stdout/stderr")


def test_errors_do_not_echo_submitted_data(captured_logs, capsys):
    requests = [
        {"lines": [LINES[0][:20], LINES[1][:20]]},          # bad_mrz
        {"lines": LINES[1]},                                # validation_error: not a list
        {"lines": LINES, "format": "XXX"},                  # validation_error: enum
        {"lines": [LINES[0], LINES[1], LINES[1], LINES[0]]},  # validation_error: too many
    ]
    for body in requests:
        r = client.post("/api/v1/mrz/parse", json=body)
        assert r.status_code == 422, r.text
        _assert_no_secrets(r.text, f"error response for {body}")
    r = client.post("/api/v1/mrz/recognize/base64", json={"image": "!" + LINES[1]})
    assert r.status_code == 400
    _assert_no_secrets(r.text, "bad_base64 response")
    out = capsys.readouterr()
    _assert_no_secrets(captured_logs.text, "logs")
    _assert_no_secrets(out.out + out.err, "stdout/stderr")


def test_personal_data_responses_are_not_cacheable():
    r = client.post("/api/v1/mrz/parse", json={"lines": LINES})
    assert r.headers["cache-control"] == "no-store"
