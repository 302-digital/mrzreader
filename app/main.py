"""MRZ recognition REST API."""

from __future__ import annotations

import base64
import binascii
import os
import tomllib
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .mrz.derived import derive
from .mrz.parser import parse_lines
from .mrz.recognizer import (ImageError, OCRError, add_visual, load_image, recognize,
                             tesseract_version)
from .schemas import (VISUAL_DESCRIPTION, Base64Request, Health, MRZResult, ParseRequest,
                      RecognitionResult, error)

MAX_UPLOAD = int(os.getenv("MRZ_MAX_UPLOAD_BYTES", 10 * 1024 * 1024))
def _flag(name: str) -> bool:
    return os.getenv(name, "true").lower() not in ("0", "false", "no", "off")


WIDGET_ENABLED = _flag("MRZ_WIDGET_ENABLED")
DEMO_ENABLED = WIDGET_ENABLED and _flag("MRZ_DEMO_ENABLED")  # the demo is built on the widget
STATIC_DIR = Path(__file__).resolve().parent / "static"

# The widget script is public and loaded by other sites as an ES module, which
# browsers fetch in CORS mode.
WIDGET_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Cross-Origin-Resource-Policy": "cross-origin",
    "Cache-Control": "no-cache",
    "X-Content-Type-Options": "nosniff",
}

# The demo page loads nothing from other origins and may use only the camera.
DEMO_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                               "img-src 'self' data: blob:; media-src 'self' blob: mediastream:; "
                               "connect-src 'self'; base-uri 'none'; form-action 'none'; "
                               "frame-ancestors 'none'",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def _version() -> str:
    with open(Path(__file__).resolve().parent.parent / "pyproject.toml", "rb") as f:
        return tomllib.load(f)["project"]["version"]


app = FastAPI(
    title="MRZ Recognition Service",
    version=_version(),
    description=(
        "Machine Readable Zone (MRZ) recognition for passports, ID cards and visas per ICAO 9303: "
        "TD1, TD2, TD3, MRV-A, MRV-B.\n\n"
        "Every error has the same shape: `{\"detail\": {\"error\": <code>, \"message\": <text>}}`."
    ),
    license_info={"name": "Proprietary"},
    openapi_tags=[
        {"name": "mrz", "description": "MRZ recognition and parsing"},
        {"name": "service", "description": "Service status"},
    ],
)

VALIDATION_422 = {"invalid_request": {"error": "validation_error", "message": "Invalid request",
                                      "errors": [{"loc": ["body", "lines"], "msg": "Field required",
                                                  "type": "missing"}]}}
BAD_REQUEST = {"bad_request": {"error": "bad_request", "message": "There was an error parsing the body"}}
IMAGE_ERRORS = {
    400: error("The body cannot be parsed, or the image is empty or cannot be decoded",
               empty_image={"error": "empty_image", "message": "Empty file"},
               bad_image={"error": "bad_image", "message": "Cannot read the image"},
               **BAD_REQUEST),
    413: error("The image exceeds `MRZ_MAX_UPLOAD_BYTES` or `MRZ_MAX_IMAGE_PIXELS`",
               too_large={"error": "too_large", "message": "File is larger than 10485760 bytes"}),
    422: error("No MRZ was found, or the request is invalid",
               mrz_not_found={"error": "mrz_not_found", "message": "No MRZ found in the image",
                              "attempts": 12, "elapsed_ms": 1519},
               **VALIDATION_422),
    503: error("The OCR engine is not available or failed",
               tesseract_unavailable={"error": "tesseract_unavailable",
                                      "message": "Tesseract is not available"}),
}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/"):
        # responses carry personal data: never cache them anywhere
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
    elif path == "/demo" or path.startswith("/demo/"):
        response.headers.update(DEMO_HEADERS)
    elif path.startswith("/widget/"):
        response.headers.update(WIDGET_HEADERS)
    return response


# Errors raised by the framework itself (unparsable body, unknown route, wrong method)
# carry a plain string; give them the same shape as every other error.
FRAMEWORK_CODES = {400: "bad_request", 404: "not_found", 405: "method_not_allowed"}


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict):
        detail = exc.detail
    else:
        detail = {"error": FRAMEWORK_CODES.get(exc.status_code, "http_error"), "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content={"detail": detail},
                        headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [{k: v for k, v in e.items() if k in ("loc", "msg", "type")} for e in exc.errors()]
    body = {"detail": {"error": "validation_error", "message": "Invalid request", "errors": errors}}
    return JSONResponse(status_code=422, content=jsonable_encoder(body))


def _fail(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status, detail={"error": code, "message": message, **extra})


def _result(result) -> dict:
    out = result.to_dict()
    out["derived"] = derive(result)
    return out


def _response(rec) -> dict:
    if rec.result is None:
        raise _fail(422, "mrz_not_found", "No MRZ found in the image",
                    attempts=rec.attempts, elapsed_ms=rec.elapsed_ms)
    out = _result(rec.result)
    out["visual"] = rec.visual
    out["meta"] = {
        "roi": dict(zip(("x", "y", "width", "height"), rec.roi)) if rec.roi else None,
        "rotation": rec.rotation,
        "attempts": rec.attempts,
        "elapsed_ms": rec.elapsed_ms,
    }
    return out


def _recognize(gray, visual: bool):
    rec = recognize(gray)
    return add_visual(gray, rec) if visual else rec


async def _recognize_bytes(data: bytes, visual: bool) -> dict:
    if not data:
        raise _fail(400, "empty_image", "Empty file")
    if len(data) > MAX_UPLOAD:
        raise _fail(413, "too_large", f"File is larger than {MAX_UPLOAD} bytes")
    try:
        gray = load_image(data)
    except ImageError as e:
        status = 413 if e.too_large else 400
        raise _fail(status, "too_large" if e.too_large else "bad_image", str(e)) from e
    try:
        rec = await run_in_threadpool(_recognize, gray, visual)
    except OCRError as e:
        raise _fail(503, "tesseract_unavailable", str(e)) from e
    return _response(rec)


@app.get("/health", tags=["service"], summary="Readiness check", response_model=Health,
         responses={503: error("Tesseract is not available",
                               tesseract_unavailable={"error": "tesseract_unavailable",
                                                      "message": "Tesseract is not available"})})
def health() -> dict:
    try:
        tess = tesseract_version()
    except OCRError as e:
        raise _fail(503, "tesseract_unavailable", "Tesseract is not available") from e
    return {"status": "ok", "tesseract": tess}


@app.post("/api/v1/mrz/recognize", tags=["mrz"], summary="Recognize MRZ in an image (multipart)",
          response_model=RecognitionResult, response_model_exclude_unset=True,
          responses=IMAGE_ERRORS)
async def recognize_upload(
    file: UploadFile = File(..., description="Document photo or scan: JPEG, PNG, WebP, TIFF or BMP"),
    visual: bool = Query(True, description=VISUAL_DESCRIPTION),
) -> dict:
    """Find the MRZ in a document image, read it and validate the check digits.

    A response with `valid: false` still carries everything that was read:
    `checks` shows which check digits failed.

    The MRZ is the only source for everything it contains. For a passport, `visual` adds the
    printed fields the MRZ does not carry; they have no check digit and never affect `valid`.
    """
    data = await file.read(MAX_UPLOAD + 1)
    return await _recognize_bytes(data, visual)


@app.post("/api/v1/mrz/recognize/base64", tags=["mrz"],
          summary="Recognize MRZ in an image (base64 JSON)",
          response_model=RecognitionResult, response_model_exclude_unset=True,
          responses={**IMAGE_ERRORS, 400: error(
              "The image is empty, cannot be decoded, or is not valid base64",
              empty_image={"error": "empty_image", "message": "Empty file"},
              bad_image={"error": "bad_image", "message": "Cannot read the image"},
              bad_base64={"error": "bad_base64", "message": "Invalid base64"},
              **BAD_REQUEST)})
async def recognize_base64(req: Base64Request) -> dict:
    """Same as `/api/v1/mrz/recognize`, with the image sent as base64 in JSON."""
    payload = req.image.split(",", 1)[1] if req.image.startswith("data:") else req.image
    try:
        data = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as e:
        raise _fail(400, "bad_base64", "Invalid base64") from e
    return await _recognize_bytes(data, req.visual)


@app.post("/api/v1/mrz/parse", tags=["mrz"], summary="Parse and validate ready MRZ lines",
          response_model=MRZResult, response_model_exclude_unset=True,
          responses={400: error("The body is not valid JSON", **BAD_REQUEST), 422: error(
              "The lines do not match any MRZ format, or the request is invalid",
              bad_mrz={"error": "bad_mrz", "message": "Cannot detect MRZ format: 2 lines of length "
                                                      "[5, 5]; expected 3x30 (TD1), 2x36 (TD2) or 2x44 (TD3)"},
              **VALIDATION_422)})
def parse(req: ParseRequest) -> dict:
    """Decode MRZ text obtained elsewhere (e.g. an NFC chip or another OCR) and check its digits.

    Common OCR confusions are tolerated: letters in numeric fields are mapped to digits
    and vice versa, and the document number is corrected when exactly one fix matches
    its check digit.
    """
    try:
        return _result(parse_lines(req.lines, req.format))
    except ValueError as e:
        raise _fail(422, "bad_mrz", str(e)) from e



if WIDGET_ENABLED:
    app.mount("/widget/", StaticFiles(directory=STATIC_DIR / "widget"), name="widget")

if DEMO_ENABLED:
    @app.get("/demo", include_in_schema=False)
    def demo_redirect() -> RedirectResponse:
        return RedirectResponse("demo/")

    app.mount("/demo/", StaticFiles(directory=STATIC_DIR / "demo", html=True), name="demo")
