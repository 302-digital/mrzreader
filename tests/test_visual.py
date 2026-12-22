"""Derived values and the visual zone: fields added on top of the MRZ, never instead of it."""

import io
import shutil
from datetime import date

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.main import app
from app.mrz.countries import country_name
from app.mrz.derived import derive
from app.mrz.parser import check_digit, parse_lines
from app.mrz.visual import Word, extract, parse_dates, segments
from app.schemas import TD3_LINES

client = TestClient(app)
needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
TODAY = date(2026, 12, 22)


def td3(surname="ERIKSSON", given="ANNA<MARIA", dob="850315", exp="300101", code="P<", state="UTO"):
    l1 = f"{code}{state}{surname}<<{given}".ljust(44, "<")[:44]
    doc = "L898902C3"
    l2 = doc + check_digit(doc) + state + dob + check_digit(dob) + "F" + exp + check_digit(exp)
    pn = "<" * 14
    l2 += pn + check_digit(pn)
    l2 += check_digit(l2[0:10] + l2[13:20] + l2[21:43])
    return [l1, l2]


# ---------- derived ----------

def test_derived_values():
    d = derive(parse_lines(td3()), TODAY)
    assert d == {"document_type": "passport", "issuing_country_name": "Utopia",
                 "nationality_name": "Utopia", "age": 41, "is_adult": True, "expired": False,
                 "days_until_expiry": 1106, "names_truncated": False}


def test_age_counts_full_years_only():
    lines = td3(dob="081223")      # turns 18 the day after TODAY
    assert derive(parse_lines(lines), TODAY)["age"] == 17
    assert derive(parse_lines(lines), TODAY)["is_adult"] is False
    assert derive(parse_lines(lines), date(2026, 12, 23))["is_adult"] is True


def test_expired_document():
    d = derive(parse_lines(TD3_LINES), TODAY)       # ICAO specimen, expired in 2012
    assert d["expired"] is True and d["days_until_expiry"] < 0


def test_failed_check_digit_gives_no_derived_date_values():
    lines = td3()
    broken = lines[1][:19] + ("0" if lines[1][19] != "0" else "1") + lines[1][20:]   # birth check digit
    d = derive(parse_lines([lines[0], broken]), TODAY)
    assert d["age"] is None and d["is_adult"] is None
    assert d["expired"] is False        # the expiry date is still trusted


def test_names_truncated():
    full = td3(surname="A" * 20, given="B" * 30)        # 2 + 3 + 20 + 2 + 30 > 44
    assert derive(parse_lines(full), TODAY)["names_truncated"] is True
    assert derive(parse_lines(td3()), TODAY)["names_truncated"] is False
    # OCR noise after the fillers is not a truncated name
    noisy = td3()
    noisy[0] = noisy[0][:40] + "KKKK"
    assert derive(parse_lines(noisy), TODAY)["names_truncated"] is False
    # ... and neither is a filler tail that came out as letters
    noisy[0] = noisy[0].rstrip("<").ljust(44, "K")
    assert derive(parse_lines(noisy), TODAY)["names_truncated"] is False


def test_country_names():
    assert country_name("D<<") == "Germany"
    assert country_name("GBR") == "United Kingdom"
    assert country_name("XXA") == "Stateless person"
    assert country_name("ZZZ") is None and country_name(None) is None


def test_parse_endpoint_returns_derived_but_no_visual():
    body = client.post("/api/v1/mrz/parse", json={"lines": td3()}).json()
    assert body["derived"]["document_type"] == "passport"
    assert "visual" not in body


# ---------- dates ----------

@pytest.mark.parametrize("text, expected", [
    ("12 AUG 2015", date(2015, 8, 12)),
    ("12 AUG/AOUT 15", date(2015, 8, 12)),
    ("O1 JAN /JAN 2O20", date(2020, 1, 1)),        # OCR read zeros as letters
    ("12.08.2015", date(2015, 8, 12)),
    ("13/02/2019", date(2019, 2, 13)),
    ("02/13/2019", date(2019, 2, 13)),             # month first: the only valid reading
    ("2015-08-12", date(2015, 8, 12)),
    ("Aug 12, 2015", date(2015, 8, 12)),
])
def test_parse_dates(text, expected):
    assert parse_dates(text, TODAY)[0] == expected


@pytest.mark.parametrize("text", ["", "ZENITH", "32 AUG 2015", "12 XYZ 2015", "L898902C3"])
def test_parse_dates_rejects(text):
    assert parse_dates(text, TODAY) == []


# ---------- layout ----------

def words(*rows):
    """rows: (x, y, text, height) -> word boxes, 0.6 em per character."""
    out = []
    for x, y, text, h in rows:
        for token in text.split():
            w = int(len(token) * h * 0.6)
            out.append(Word(token, x, y, w, h, 90.0))
            x += w + int(h * 0.5)
    return out


PAGE = [
    (420, 100, "Surname / Nom", 20), (420, 130, "ERIKSSON", 30),
    (420, 200, "Given names / Prénoms", 20), (420, 230, "ANNA MARIA", 30),
    (420, 300, "Date of birth / Date de naissance", 20), (420, 330, "15 MAR/MARS 85", 30),
    (900, 300, "Place of birth / Lieu de naissance", 20), (900, 330, "ZENITH", 30),
    (420, 400, "Date of issue / Date de délivrance", 20), (420, 430, "02 JAN/JAN 20", 30),
    (900, 400, "Authority / Autorité", 20), (900, 430, "PASSPORT OFFICE", 30),
    (420, 500, "Date of expiry / Date d'expiration", 20), (420, 530, "01 JAN/JAN 30", 30),
]


def test_fields_are_found_by_caption():
    v = extract(words(*PAGE), parse_lines(td3()), TODAY)
    assert v["place_of_birth"] == {"value": "ZENITH", "confidence": 0.9}
    assert v["authority"] == {"value": "PASSPORT OFFICE", "confidence": 0.9}
    assert v["issue_date"] == {"value": "2020-01-02", "raw": "02 JAN/JAN 20", "confidence": 0.9}


def test_columns_of_one_row_stay_apart():
    segs = segments(words(*PAGE))
    assert "ZENITH" in [s.text for s in segs]
    assert "15 MAR/MARS 85" in [s.text for s in segs]


def test_caption_on_two_lines_and_inline_value():
    page = [
        (420, 300, "Place of birth", 20), (420, 325, "Lieu de naissance", 20), (420, 355, "ZENITH", 30),
        (420, 450, "Authority: PASSPORT OFFICE", 24),
    ]
    v = extract(words(*page), parse_lines(td3()), TODAY)
    assert v["place_of_birth"]["value"] == "ZENITH"
    assert v["authority"]["value"] == "PASSPORT OFFICE"


def test_missing_value_is_not_borrowed_from_the_next_field():
    page = [
        (420, 300, "Place of birth / Lieu de naissance", 20),
        (420, 360, "Date of expiry / Date d'expiration", 20), (420, 390, "01 JAN/JAN 30", 30),
    ]
    v = extract(words(*page), parse_lines(td3()), TODAY)
    assert v == {"place_of_birth": None, "issue_date": None, "authority": None}


def test_value_of_the_next_field_is_not_taken_when_own_value_is_unreadable():
    """The caption of the next field was misread, so nothing marks where its value starts."""
    page = [
        (900, 300, "Place of birth / Lieu de naissance", 20),
        (900, 400, "Athonty / Atorte", 20), (900, 430, "PASSPORT OFFICE", 30),
    ]
    assert extract(words(*page), parse_lines(td3()), TODAY)["place_of_birth"] is None


def test_doubtful_reading_is_dropped():
    page = [(900, 300, "Place of birth", 20), (900, 330, "ZENITH", 30)]
    boxes = words(*page)
    assert extract(boxes, parse_lines(td3()), TODAY)["place_of_birth"]["value"] == "ZENITH"
    boxes[-1].conf = 40.0
    assert extract(boxes, parse_lines(td3()), TODAY)["place_of_birth"] is None


def test_issue_date_without_caption_needs_both_mrz_dates():
    page = [(420, 330, "15 MAR/MARS 85", 30), (420, 430, "02 JAN/JAN 20", 30), (420, 530, "01 JAN/JAN 30", 30)]
    lines = td3()
    broken = lines[1][:27] + ("0" if lines[1][27] != "0" else "1") + lines[1][28:]   # expiry check digit
    assert extract(words(*page), parse_lines([lines[0], broken]), TODAY)["issue_date"] is None


def test_issue_date_without_caption_is_the_date_that_is_not_in_the_mrz():
    page = [(420, 330, "15 MAR/MARS 85", 30), (420, 430, "02 JAN/JAN 20", 30), (420, 530, "01 JAN/JAN 30", 30)]
    v = extract(words(*page), parse_lines(td3()), TODAY)
    assert v["issue_date"]["value"] == "2020-01-02"
    assert v["issue_date"]["confidence"] < 0.9      # found without its caption: less certain


def test_issue_date_must_fit_between_birth_and_expiry():
    page = [(420, 400, "Date of issue", 20), (420, 430, "02 JAN 1980", 30)]      # before birth
    assert extract(words(*page), parse_lines(td3()), TODAY)["issue_date"] is None
    page = [(420, 400, "Date of issue", 20), (420, 430, "02 JAN 2031", 30)]      # after expiry
    assert extract(words(*page), parse_lines(td3()), TODAY)["issue_date"] is None


# ---------- end to end ----------

def render_passport(lines, issue="02 JAN/JAN 20", captions=True) -> bytes:
    w, h = 1400, 1000
    img = Image.new("L", (w, h), 235)
    d = ImageDraw.Draw(img)
    mono = ImageFont.truetype("DejaVuSansMono.ttf", 40)
    cap = ImageFont.truetype("DejaVuSans.ttf", 20)
    val = ImageFont.truetype("DejaVuSans-Bold.ttf", 30)
    d.rectangle((60, 120, 360, 520), fill=180)
    d.text((60, 40), "UTOPIA", fill=40, font=val)
    d.text((900, 40), "PASSPORT / PASSEPORT", fill=40, font=val)
    for x, y, text, size in PAGE:
        if text == "02 JAN/JAN 20":
            text = issue
        if size == 20 and not captions:
            continue
        d.text((x, y), text, fill=30, font=cap if size == 20 else val)
    for i, line in enumerate(lines):
        d.text((50, 780 + i * 70), line, fill=10, font=mono)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def post(image, **params):
    return client.post("/api/v1/mrz/recognize", params=params,
                       files={"file": ("p.jpg", image, "image/jpeg")})


@needs_tesseract
def test_passport_page_end_to_end():
    r = post(render_passport(td3()))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["valid"]
    v = body["visual"]
    assert v["place_of_birth"]["value"] == "ZENITH"
    assert v["authority"]["value"] == "PASSPORT OFFICE"
    assert v["issue_date"]["value"] == "2020-01-02"
    for field in v.values():
        assert 0.5 < field["confidence"] <= 1
    # the MRZ stays the source of everything it contains
    assert body["fields"]["surname"] == "ERIKSSON" and body["fields"]["given_names"] == "ANNA MARIA"
    assert body["fields"]["birth_date"] == "1985-03-15"
    assert body["derived"]["issuing_country_name"] == "Utopia"


@needs_tesseract
def test_visual_text_never_replaces_mrz_fields():
    """The page prints another name than the MRZ: the MRZ wins and `valid` is untouched."""
    r = post(render_passport(td3(surname="SMITH", given="JOHN")))
    body = r.json()
    assert body["valid"]
    assert body["fields"]["surname"] == "SMITH" and body["fields"]["given_names"] == "JOHN"
    assert set(body["visual"]) == {"place_of_birth", "issue_date", "authority"}


@needs_tesseract
def test_passport_page_upside_down_on_a_table():
    page = Image.open(io.BytesIO(render_passport(td3())))
    table = Image.new("L", (1900, 1500), 90)
    turned = page.rotate(4, expand=True, fillcolor=90)
    table.paste(turned, ((1900 - turned.width) // 2, (1500 - turned.height) // 2))
    buf = io.BytesIO()
    table.rotate(180).save(buf, "JPEG", quality=85)
    body = post(buf.getvalue()).json()
    assert body["valid"] and body["meta"]["rotation"] == 180
    assert body["visual"]["place_of_birth"]["value"] == "ZENITH"
    assert body["visual"]["issue_date"]["value"] == "2020-01-02"
    assert body["visual"]["authority"]["value"] == "PASSPORT OFFICE"


@needs_tesseract
def test_base64_endpoint_takes_the_visual_flag():
    import base64
    image = base64.b64encode(render_passport(td3())).decode()
    on = client.post("/api/v1/mrz/recognize/base64", json={"image": image}).json()
    off = client.post("/api/v1/mrz/recognize/base64", json={"image": image, "visual": False}).json()
    assert on["visual"]["place_of_birth"]["value"] == "ZENITH" and off["visual"] is None


@needs_tesseract
def test_visual_can_be_switched_off():
    assert post(render_passport(td3()), visual="false").json()["visual"] is None


@needs_tesseract
def test_visual_is_for_passports_only():
    body = post(render_passport(td3(code="V<"))).json()      # a visa in the same layout
    assert body["format"] == "MRVA" and body["visual"] is None


@needs_tesseract
def test_unreadable_visual_zone_does_not_fail_the_request():
    body = post(render_passport(td3(), captions=False, issue="")).json()
    assert body["valid"]
    assert body["visual"] == {"place_of_birth": None, "issue_date": None, "authority": None}


@needs_tesseract
def test_visual_ocr_failure_keeps_the_mrz_result(monkeypatch):
    from app.mrz import recognizer, visual
    from app.mrz.recognizer import OCRError

    def boom(*_):
        raise OCRError("Tesseract failed")

    monkeypatch.setattr(visual, "_ocr_words", boom)
    body = post(render_passport(td3())).json()
    assert body["valid"] and body["visual"] is None
    assert recognizer.TESS_CMD      # the MRZ pass itself was not touched


@needs_tesseract
def test_visual_fields_are_not_logged_or_written(caplog, capsys, tmp_path, monkeypatch):
    import logging
    import os
    import tempfile

    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    before = set(os.listdir("/tmp"))

    body = post(render_passport(td3())).json()
    assert body["visual"]["place_of_birth"]["value"] == "ZENITH"

    out = capsys.readouterr()
    for secret in ("ZENITH", "PASSPORT OFFICE", "2020-01-02", "ERIKSSON"):
        assert secret not in caplog.text and secret not in out.out + out.err
    assert list(tmp_path.iterdir()) == [] and set(os.listdir("/tmp")) - before == set()
