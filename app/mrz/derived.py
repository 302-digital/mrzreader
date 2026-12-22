"""Values computed from the MRZ fields alone: nothing here is read from the image."""

from __future__ import annotations

from datetime import date

from .countries import country_name
from .parser import NOISE_TAIL, MRZResult, _alpha

ADULT_AGE = 18

# Where the name field sits in each format: (line index, start, end)
NAME_FIELD = {"TD3": (0, 5, 44), "MRVA": (0, 5, 44), "TD2": (0, 5, 36), "MRVB": (0, 5, 36),
              "TD1": (2, 0, 30)}


def _document_type(code: str | None) -> str:
    first = (code or "")[:1]
    if first == "P":
        return "passport"
    if first == "V":
        return "visa"
    if first in ("I", "A", "C"):
        return "id_card"
    return "other"


def _date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def names_truncated(result: MRZResult) -> bool:
    """A name that does not fit is cut off, and then no filler is left at the end of the field.

    A run of three fillers anywhere means the name ended there (what follows is OCR noise),
    and so does a filler tail misread as K, C or G.
    """
    line, start, end = NAME_FIELD[result.format]
    name = result.lines[line][start:end]
    return (bool(name) and not name.endswith("<") and "<<<" not in name
            and not NOISE_TAIL.search(_alpha(name)))


def derive(result: MRZResult, today: date | None = None) -> dict:
    """Derived values. A date whose check digit failed is not trusted: what depends on it is null."""
    today = today or date.today()
    f, checks = result.fields, result.checks

    birth = _date(f.get("birth_date")) if checks.get("birth_date") else None
    expiry = _date(f.get("expiry_date")) if checks.get("expiry_date") else None

    age = None
    if birth and birth <= today:
        age = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))

    return {
        "document_type": _document_type(f.get("document_code")),
        "issuing_country_name": country_name(f.get("issuing_country")),
        "nationality_name": country_name(f.get("nationality")),
        "age": age,
        "is_adult": None if age is None else age >= ADULT_AGE,
        "expired": None if expiry is None else expiry < today,
        "days_until_expiry": None if expiry is None else (expiry - today).days,
        "names_truncated": names_truncated(result),
    }
