"""Request and response models: the source of the OpenAPI specification."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MRZFormat = Literal["TD1", "TD2", "TD3", "MRVA", "MRVB"]

TD3_LINES = ["P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
             "L898902C36UTO7408122F1204159ZE184226B<<<<<10"]


# ---------- requests ----------

class ParseRequest(BaseModel):
    lines: list[str] = Field(
        ..., min_length=2, max_length=3,
        description="MRZ lines, top to bottom: 3 lines of 30 chars (TD1), "
                    "2 of 36 (TD2, MRV-B) or 2 of 44 (TD3, MRV-A).",
        examples=[TD3_LINES],
    )
    format: MRZFormat | None = Field(
        None, description="Force a format; detected from the lines when omitted.")


VISUAL_DESCRIPTION = ("Also read the printed fields the MRZ does not carry (passports only): "
                      "place of birth, date of issue and issuing authority.")


class Base64Request(BaseModel):
    image: str = Field(
        ..., description="Base64-encoded JPEG/PNG/WebP/TIFF/BMP image. "
                         "A data URL (`data:image/jpeg;base64,...`) is accepted.",
        examples=["data:image/jpeg;base64,/9j/4AAQSkZJRgABAQ..."],
    )
    visual: bool = Field(True, description=VISUAL_DESCRIPTION)


# ---------- responses ----------

class MRZFields(BaseModel):
    """Decoded fields. Which keys are present depends on the format."""

    model_config = ConfigDict(extra="forbid")

    document_code: str = Field(..., description="Document code: P (passport), I/A/C (ID), V (visa)...")
    issuing_country: str = Field(..., description="ICAO 3-letter code of the issuing state")
    surname: str
    given_names: str = Field(..., description="Given names separated by spaces")
    document_number: str = Field(..., description="Document number without filler characters")
    nationality: str = Field(..., description="ICAO 3-letter nationality code")
    birth_date: str | None = Field(..., description="ISO 8601 date; null if the raw value is not a valid date")
    birth_date_raw: str = Field(..., description="Raw YYMMDD value from the MRZ")
    sex: Literal["M", "F", "X"] | None = Field(..., description="X means unspecified; null if unreadable")
    expiry_date: str | None = Field(..., description="ISO 8601 date; null if the raw value is not a valid date")
    expiry_date_raw: str = Field(..., description="Raw YYMMDD value from the MRZ")
    personal_number: str | None = Field(None, description="TD3 only")
    optional_data: str | None = Field(None, description="TD2, MRV-A, MRV-B")
    optional_data_1: str | None = Field(None, description="TD1 only, line 1")
    optional_data_2: str | None = Field(None, description="TD1 only, line 2")


class MRZChecks(BaseModel):
    """Check digit results: true means the digit matched."""

    model_config = ConfigDict(extra="forbid")

    document_number: bool
    birth_date: bool
    expiry_date: bool
    personal_number: bool | None = Field(None, description="TD3 only")
    composite: bool | None = Field(None, description="TD1, TD2, TD3; visas have no composite digit")


class Correction(BaseModel):
    field: str = Field(..., examples=["document_number"])
    original: str = Field(..., examples=["L8989O2C3"])
    corrected: str = Field(..., examples=["L898902C3"])


class Derived(BaseModel):
    """Computed from the MRZ fields and today's date; nothing here is read from the image.

    Values that depend on a date are null when that date is unreadable or its check digit failed.
    """

    model_config = ConfigDict(extra="forbid")

    document_type: Literal["passport", "visa", "id_card", "other"] = Field(
        ..., description="From the first letter of the document code")
    issuing_country_name: str | None = Field(..., description="English name; null for an unknown code")
    nationality_name: str | None = Field(..., description="English name; null for an unknown code")
    age: int | None = Field(..., description="Full years on the server's current date")
    is_adult: bool | None = Field(..., description="Age is 18 or more")
    expired: bool | None = Field(..., description="The expiry date is in the past")
    days_until_expiry: int | None = Field(..., description="Negative when expired")
    names_truncated: bool = Field(
        ..., description="The name did not fit into the MRZ and was cut off there, so "
                         "`surname` / `given_names` may be incomplete")


class VisualField(BaseModel):
    value: str
    confidence: float = Field(..., ge=0, le=1, description="OCR confidence; there is no check digit")


class VisualDate(BaseModel):
    value: str = Field(..., description="ISO 8601 date")
    raw: str = Field(..., description="The text the date was read from")
    confidence: float = Field(..., ge=0, le=1, description="OCR confidence; there is no check digit")


class VisualZone(BaseModel):
    """Printed fields that the MRZ does not carry, read with plain OCR.

    Unlike `fields`, nothing here is protected by a check digit, and none of it affects `valid`.
    A field is null when its caption or value could not be read.
    """

    model_config = ConfigDict(extra="forbid")

    place_of_birth: VisualField | None
    issue_date: VisualDate | None = Field(
        ..., description="Always later than the date of birth and earlier than the date of expiry")
    authority: VisualField | None = Field(..., description="Issuing authority")


DERIVED_EXAMPLE = {"document_type": "passport", "issuing_country_name": "Utopia",
                   "nationality_name": "Utopia", "age": 52, "is_adult": True, "expired": True,
                   "days_until_expiry": -5364, "names_truncated": False}


class MRZResult(BaseModel):
    format: MRZFormat
    valid: bool = Field(..., description="All check digits matched. The name line has no check "
                                         "digit, so verify names even when valid is true.")
    score: float = Field(..., ge=0, le=1, description="Share of check digits that matched")
    lines: list[str] = Field(..., description="MRZ lines as read and normalized to the format length")
    fields: MRZFields
    derived: Derived
    checks: MRZChecks
    corrections: list[Correction] = Field(
        ..., description="Automatic fixes of OCR confusions: O/0, I/1, B/8... in the document "
                         "number, accepted by a check digit, and filler characters misread as "
                         "K, C or G that were removed from the end of a name (no check digit "
                         "confirms those)")

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "format": "TD3", "valid": True, "score": 1.0, "lines": TD3_LINES,
        "fields": {"document_code": "P", "issuing_country": "UTO", "surname": "ERIKSSON",
                   "given_names": "ANNA MARIA", "document_number": "L898902C3",
                   "nationality": "UTO", "birth_date": "1974-08-12", "birth_date_raw": "740812",
                   "sex": "F", "expiry_date": "2012-04-15", "expiry_date_raw": "120415",
                   "personal_number": "ZE184226B"},
        "derived": DERIVED_EXAMPLE,
        "checks": {"document_number": True, "birth_date": True, "expiry_date": True,
                   "personal_number": True, "composite": True},
        "corrections": [],
    }]})


class ROI(BaseModel):
    x: int
    y: int
    width: int
    height: int


class RecognitionMeta(BaseModel):
    roi: ROI | None = Field(..., description="MRZ region in the (EXIF-oriented, possibly rotated) image")
    rotation: Literal[0, 180] = Field(..., description="Rotation applied to the image to read the MRZ")
    attempts: int = Field(..., description="Number of OCR passes")
    elapsed_ms: int


class RecognitionResult(MRZResult):
    visual: VisualZone | None = Field(
        ..., description="Passports only; null for other documents, when `visual=false` was "
                         "requested, or when the extra OCR pass failed")
    meta: RecognitionMeta

    model_config = ConfigDict(json_schema_extra={"examples": [{
        **MRZResult.model_config["json_schema_extra"]["examples"][0],
        "visual": {"place_of_birth": {"value": "ZENITH", "confidence": 0.93},
                   "issue_date": {"value": "2002-04-16", "raw": "16 APR/AVR 02", "confidence": 0.91},
                   "authority": {"value": "PASSPORT OFFICE", "confidence": 0.9}},
        "meta": {"roi": {"x": 16, "y": 778, "width": 1133, "height": 122},
                 "rotation": 0, "attempts": 3, "elapsed_ms": 327},
    }]})


class Health(BaseModel):
    status: Literal["ok"]
    tesseract: str = Field(..., examples=["5.5.0"])


ErrorCode = Literal["bad_request", "empty_image", "bad_image", "bad_base64", "too_large",
                    "mrz_not_found", "bad_mrz", "validation_error", "tesseract_unavailable",
                    "not_found", "method_not_allowed", "http_error"]


class ErrorDetail(BaseModel):
    error: ErrorCode = Field(..., description="Machine-readable error code")
    message: str = Field(..., description="Human-readable description")
    attempts: int | None = Field(None, description="mrz_not_found only")
    elapsed_ms: int | None = Field(None, description="mrz_not_found only")
    errors: list[dict] | None = Field(None, description="validation_error only: per-field details")


class ErrorResponse(BaseModel):
    detail: ErrorDetail


def error(description: str, **examples: dict) -> dict:
    """OpenAPI `responses` entry for an error status with named examples."""
    return {
        "model": ErrorResponse,
        "description": description,
        "content": {"application/json": {"examples": {
            name: {"value": {"detail": value}} for name, value in examples.items()
        }}},
    }
