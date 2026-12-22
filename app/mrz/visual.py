"""Visual inspection zone of a passport: the printed fields the MRZ does not carry.

Reads place of birth, date of issue and issuing authority with plain English OCR.
The MRZ stays the only source for everything it contains: nothing read here ever
replaces an MRZ field, and none of it has a check digit, so every value comes with
a confidence instead of a guarantee.

Fields are found by their English captions ("Place of birth", "Date of issue",
"Authority"), which ICAO 9303 asks for on every passport, and the value is the text
printed under (or right after) the caption.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher

import cv2
import numpy as np

from .parser import MRZResult

VISUAL_LANG = os.getenv("MRZ_VISUAL_LANG", "eng")
VISUAL_WIDTH = 1800       # OCR working width of the page crop
VISUAL_MAX_HEIGHT = 2000
MAX_VALUE_LENGTH = 80
# A value sits right under its caption (or under a second-language caption line). Looking
# further down would pick up the value of the next field when this one is unreadable.
MAX_GAP = 3.0             # in caption heights, from the caption's bottom to the value's top
# Nothing here has a check digit, so a doubtful reading is dropped: a missing field is
# better than a wrong one.
MIN_CONFIDENCE = 0.55

LABELS = {
    "place_of_birth": ["place of birth", "birthplace"],
    "issue_date": ["date of issue", "date of issuance", "issue date", "issued on"],
    "authority": ["issuing authority", "issuing office", "authority", "issued by"],
}
# Captions of fields we do not report: a value search must not run into them.
OTHER_LABELS = ["surname", "given names", "nationality", "date of birth", "sex", "date of expiry",
                "date of expiration", "passport no", "personal no", "holder's signature", "signature",
                "type", "code", "country code"]

MONTHS = {m: i + 1 for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}


@dataclass
class Word:
    text: str
    x: int
    y: int
    w: int
    h: int
    conf: float

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h


@dataclass
class Segment:
    """Words of one text row that sit next to each other (one column of the page)."""
    words: list[Word]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def x(self) -> int:
        return self.words[0].x

    @property
    def right(self) -> int:
        return self.words[-1].right

    @property
    def y(self) -> int:
        return min(w.y for w in self.words)

    @property
    def bottom(self) -> int:
        return max(w.bottom for w in self.words)

    @property
    def h(self) -> int:
        return int(np.median([w.h for w in self.words]))

    @property
    def conf(self) -> float:
        return _confidence(self.words)


def _confidence(words: list[Word]) -> float:
    """0..100. One badly read word spoils the value, so the worst word weighs in."""
    confs = [w.conf for w in words]
    return 0.7 * sum(confs) / len(confs) + 0.3 * min(confs)


# ---------- OCR ----------

def _ocr_words(img: np.ndarray, tess_cmd: str, timeout: float) -> list[Word]:
    """Tesseract word boxes. In memory only, like the MRZ pass: stdin in, stdout out."""
    from .recognizer import OCRError

    ok, png = cv2.imencode(".png", img)
    if not ok:
        return []
    try:
        out = subprocess.run(
            [tess_cmd, "stdin", "stdout", "-l", VISUAL_LANG, "--oem", "1", "--psm", "11",
             "-c", "tessedit_create_tsv=1"],
            input=png.tobytes(), capture_output=True, timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError) as e:
        raise OCRError("Tesseract failed") from e
    return parse_tsv(out.stdout.decode("utf-8", errors="replace"))


def parse_tsv(tsv: str) -> list[Word]:
    words = []
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5":
            continue
        text = cols[11].strip()
        try:
            x, y, w, h, conf = int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9]), float(cols[10])
        except ValueError:
            continue
        if text and conf >= 0 and w > 0 and h > 0:
            words.append(Word(text, x, y, w, h, conf))
    return words


# ---------- layout ----------

def segments(words: list[Word]) -> list[Segment]:
    """Group words into rows, then split each row where the gap is wider than a column gutter."""
    rows: list[list[Word]] = []
    for word in sorted(words, key=lambda w: w.y + w.h / 2):
        cy = word.y + word.h / 2
        for row in rows:
            ref = row[-1]
            if abs((ref.y + ref.h / 2) - cy) < 0.5 * max(ref.h, word.h):
                row.append(word)
                break
        else:
            rows.append([word])
    out = []
    for row in rows:
        row.sort(key=lambda w: w.x)
        current = [row[0]]
        for word in row[1:]:
            gutter = 2.2 * max(current[-1].h, word.h)
            if word.x - current[-1].right > gutter:
                out.append(Segment(current))
                current = [word]
            else:
                current.append(word)
        out.append(Segment(current))
    out.sort(key=lambda s: (s.y, s.x))
    return out


def _norm(text: str) -> str:
    return re.sub(r"[^a-z ]+", " ", text.lower()).strip()


def _match_label(seg: Segment, phrases: list[str]) -> tuple[int, int] | None:
    """Find a caption in a segment: (index of its first word, index after its last word)."""
    tokens = [_norm(w.text) for w in seg.words]
    best: tuple[float, int, int] | None = None
    for phrase in phrases:
        n = len(phrase.split())
        for i in range(len(tokens)):
            for j in range(i + 1, min(len(tokens), i + n + 1) + 1):
                cand = " ".join(t for t in tokens[i:j] if t)
                if not cand:
                    continue
                ratio = SequenceMatcher(None, cand, phrase).ratio()
                # a different word count ("passport" for "passport no") needs a near-exact match
                needed = 0.84 if len(cand.split()) == n else 0.92
                if ratio >= needed and (best is None or ratio > best[0]):
                    best = (ratio, i, j)
    return (best[1], best[2]) if best else None


def _is_caption(seg: Segment) -> bool:
    """Captions are printed in lower or mixed case and small; values in capitals."""
    if any(_match_label(seg, phrases) for phrases in LABELS.values()):
        return True
    if _match_label(seg, OTHER_LABELS):
        return True
    letters = [c for c in seg.text if c.isalpha()]
    if not letters or any(c.isdigit() for c in seg.text):
        return False
    return sum(c.islower() for c in letters) / len(letters) > 0.5


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" .,:;|/\\-_'\"")
    return text[:MAX_VALUE_LENGTH]


@dataclass
class Found:
    text: str
    conf: float      # 0..1


def find_value(segs: list[Segment], key: str) -> Found | None:
    """The value printed for a caption: right after it ("Caption: VALUE") or on the line below."""
    for seg in segs:
        hit = _match_label(seg, LABELS[key])
        if not hit:
            continue
        start, end = hit
        label_x, label_h = seg.words[start].x, seg.h

        # "Caption: VALUE" on one line
        rest = seg.words[end:]
        if seg.words[end - 1].text.rstrip().endswith(":") or (rest and rest[0].text.startswith(":")):
            text = _clean(" ".join(w.text for w in rest))
            if text:
                return Found(text, _confidence(rest) / 100)

        # the column ends where the next caption of the same row starts
        same_row = [s for s in segs if s is not seg and abs(s.y - seg.y) < label_h and s.x > seg.x]
        col_right = min((s.x for s in same_row), default=10 ** 9)

        below = [s for s in segs
                 if s.y >= seg.bottom - 0.3 * label_h and s.y - seg.bottom < MAX_GAP * label_h
                 and s.right > label_x - label_h and s.x < col_right - label_h
                 and abs(s.x - label_x) < 6 * label_h]
        below.sort(key=lambda s: (s.y, abs(s.x - label_x)))
        skipped = None
        for cand in below:
            if _is_caption(cand):
                # a second-language caption line; a real caption of another field ends the search
                if any(_match_label(cand, p) for p in LABELS.values()) or _match_label(cand, OTHER_LABELS):
                    if cand.y - seg.bottom > 0.8 * label_h:
                        break
                skipped = skipped or cand
                continue
            text = _clean(cand.text)
            if text:
                return Found(text, cand.conf / 100)
        # A mixed-case line may be the value ("Zenith") or a caption that was misread or is
        # in another language; "/" separates the languages of a caption, never a place name.
        if skipped is not None and "/" not in skipped.text and not _match_label(skipped, OTHER_LABELS):
            text = _clean(skipped.text)
            if len(text) >= 2:
                return Found(text, 0.6 * skipped.conf / 100)
    return None


# ---------- dates ----------

_DIGIT_FIX = str.maketrans("OoQDIl|SsBZ", "00001115582")


def _month(token: str) -> int | None:
    return MONTHS.get(re.sub(r"[^A-Z]", "", token.upper())[:3])


def _year(text: str, today: date) -> int:
    y = int(text)
    if len(text) == 4:
        return y
    return 2000 + y if 2000 + y <= today.year else 1900 + y


def _make(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_dates(text: str, today: date | None = None) -> list[date]:
    """Every date that can be read from the text, most likely reading first."""
    today = today or date.today()
    found: list[date] = []

    def add(d: date | None) -> None:
        if d and d not in found:
            found.append(d)

    # 12 AUG 2015, 12 AUG/AOUT 15, 12-Aug-2015
    for m in re.finditer(r"(?<![\w])([0-9OoIl]{1,2})[ .\-/]{0,3}([A-Za-z]{3,9})(?:\s*/\s*([A-Za-z\u00C0-\u017F]{3,9}))?"
                         r"[ .\-/]{0,3}([0-9OoIl]{4}|[0-9OoIl]{2})(?![\w])", text):
        day, y = m.group(1).translate(_DIGIT_FIX), m.group(4).translate(_DIGIT_FIX)
        month = _month(m.group(2)) or (_month(m.group(3)) if m.group(3) else None)
        if month and day.isdigit() and y.isdigit():
            add(_make(_year(y, today), month, int(day)))
    # AUG 12, 2015
    for m in re.finditer(r"(?<![\w])([A-Za-z]{3,9})[ .]{1,2}(\d{1,2}),?[ ]{1,2}(\d{4})(?![\w])", text):
        if _month(m.group(1)):
            add(_make(int(m.group(3)), _month(m.group(1)), int(m.group(2))))
    # 2015-08-12
    for m in re.finditer(r"(?<![\d])(\d{4})[ .\-/](\d{1,2})[ .\-/](\d{1,2})(?![\d])", text):
        add(_make(int(m.group(1)), int(m.group(2)), int(m.group(3))))
    # 12.08.2015 (day first, as passports print it; month first only if that is the sole valid reading)
    for m in re.finditer(r"(?<![\d])(\d{1,2})[ .\-/](\d{1,2})[ .\-/](\d{4})(?![\d])", text):
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        add(_make(y, b, a))
        add(_make(y, a, b))
    return found


def _plausible(d: date, birth: date | None, expiry: date | None, today: date) -> bool:
    if d > today or d.year < 1950:
        return False
    if birth and d <= birth:
        return False
    if expiry and d >= expiry:
        return False
    return True


def _validity_bonus(d: date, expiry: date | None) -> bool:
    """Passports are valid for a whole number of years, usually 5 or 10, give or take a day."""
    if not expiry:
        return False
    for years in (10, 5, 3, 2, 1):
        try:
            anniversary = d.replace(year=d.year + years)
        except ValueError:      # 29 February
            anniversary = d.replace(year=d.year + years, day=28)
        if abs((expiry - anniversary).days) <= 2:
            return True
    return False


def _best_reading(readings: list[date], birth: date | None, expiry: date | None,
                  today: date) -> date | None:
    """One date out of the possible readings of a text (12.08 may be August or December)."""
    ok = [d for d in readings if _plausible(d, birth, expiry, today)]
    return next((d for d in ok if _validity_bonus(d, expiry)), ok[0] if ok else None)


def find_issue_date(segs: list[Segment], birth: date | None, expiry: date | None,
                    today: date | None = None) -> dict | None:
    today = today or date.today()
    labelled = find_value(segs, "issue_date")
    if labelled:
        d = _best_reading(parse_dates(labelled.text, today), birth, expiry, today)
        conf = labelled.conf * (1.0 if d and _validity_bonus(d, expiry) else 0.85)
        if d and conf >= MIN_CONFIDENCE:
            return {"value": d.isoformat(), "raw": labelled.text, "confidence": round(conf, 2)}

    # No readable caption: a passport page carries three dates, and two of them are in the MRZ.
    # That only works when both are known, otherwise the birth or expiry date could be taken.
    if not (birth and expiry):
        return None
    candidates: list[tuple[date, Segment]] = []
    for seg in segs:
        readings = [d for d in parse_dates(seg.text, today) if d not in (birth, expiry)]
        d = _best_reading(readings, birth, expiry, today)
        if d and all(d != c[0] for c in candidates):
            candidates.append((d, seg))
    strong = [c for c in candidates if _validity_bonus(c[0], expiry)]
    pick = strong[0] if len(strong) == 1 else candidates[0] if len(candidates) == 1 else None
    if pick is None:
        return None
    d, seg = pick
    conf = (0.75 if pick in strong else 0.55) * seg.conf / 100
    if conf < MIN_CONFIDENCE:
        return None
    return {"value": d.isoformat(), "raw": _clean(seg.text), "confidence": round(conf, 2)}


# ---------- entry point ----------

def _page_crop(img: np.ndarray, roi: tuple[int, int, int, int], angle: float, precise: bool) -> np.ndarray:
    """The page above the MRZ. The MRZ is 112 mm of a 125 mm wide page and the visual zone
    above it is 65 mm high, so its place follows from the MRZ box."""
    h, w = img.shape
    if not precise:
        return img
    x, y, rw, rh = roi
    if abs(angle) >= 0.3:
        m = cv2.getRotationMatrix2D((x + rw / 2, y + rh / 2), angle, 1.0)
        img = cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    x0, x1 = max(0, int(x - 0.08 * rw)), min(w, int(x + rw + 0.08 * rw))
    y0, y1 = max(0, int(y - 0.66 * rw)), min(h, y + int(0.15 * rh))
    if y1 - y0 < 40 or x1 - x0 < 40:
        return img
    return img[y0:y1, x0:x1]


def _flatten(img: np.ndarray) -> np.ndarray:
    """Even out the lighting and wash out the security background.

    A closing removes everything thin and dark (text, guilloche lines) and leaves the paper;
    dividing by it makes the paper white whatever the lighting. The pale pattern ends up
    near white and is clipped, the print stays dark.
    """
    k = max(15, (img.shape[0] // 30) | 1)
    paper = cv2.morphologyEx(img, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    paper = cv2.blur(paper, (k, k))
    ratio = img.astype(np.float32) / np.maximum(paper.astype(np.float32), 1.0)
    return (np.clip((ratio - 0.3) / (0.8 - 0.3), 0, 1) * 255).astype(np.uint8)


def _field(found: Found | None) -> dict | None:
    if not found or len(found.text) < 2 or not any(c.isalpha() for c in found.text):
        return None
    if found.conf < MIN_CONFIDENCE:
        return None
    return {"value": found.text, "confidence": round(found.conf, 2)}


def applies(result: MRZResult) -> bool:
    return result.format == "TD3" and (result.fields.get("document_code") or "").startswith("P")


def extract(words: list[Word], result: MRZResult, today: date | None = None) -> dict:
    """Visual-zone fields from OCR word boxes."""
    def iso(key: str) -> date | None:
        value = result.fields.get(key)
        try:
            return date.fromisoformat(value) if value and result.checks.get(key) else None
        except ValueError:
            return None

    segs = segments(words)
    return {
        "place_of_birth": _field(find_value(segs, "place_of_birth")),
        "issue_date": find_issue_date(segs, iso("birth_date"), iso("expiry_date"), today),
        "authority": _field(find_value(segs, "authority")),
    }


def read_visual(gray: np.ndarray, result: MRZResult, roi: tuple[int, int, int, int] | None,
                rotation: int, angle: float, precise: bool,
                tess_cmd: str, timeout: float) -> dict | None:
    """Read the visual zone of a passport page; None when the document is not a passport."""
    if not applies(result) or roi is None:
        return None
    img = gray if rotation == 0 else cv2.rotate(gray, cv2.ROTATE_180)
    crop = _page_crop(img, roi, angle, precise)
    ch, cw = crop.shape
    f = min(VISUAL_WIDTH / cw, VISUAL_MAX_HEIGHT / ch, 3.0)
    if abs(f - 1) > 0.05:
        interp = cv2.INTER_CUBIC if f > 1 else cv2.INTER_AREA
        crop = cv2.resize(crop, (max(1, int(cw * f)), max(1, int(ch * f))), interpolation=interp)
    return extract(_ocr_words(_flatten(crop), tess_cmd, timeout), result)
