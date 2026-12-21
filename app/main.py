"""REST API распознавания MRZ."""

from __future__ import annotations

import base64
import binascii
import os

import pytesseract
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .mrz.parser import parse_lines
from .mrz.recognizer import ImageError, load_image, recognize

MAX_UPLOAD = int(os.getenv("MRZ_MAX_UPLOAD_BYTES", 10 * 1024 * 1024))

app = FastAPI(
    title="MRZ Recognition Service",
    version="1.0.0",
    description="Распознавание машиночитаемой зоны (MRZ) паспортов, ID-карт и виз по ICAO 9303.",
)


class ParseRequest(BaseModel):
    lines: list[str] = Field(..., min_length=2, max_length=3,
                             examples=[["P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
                                        "L898902C36UTO7408122F1204159ZE184226B<<<<<10"]])
    format: str | None = Field(None, pattern="^(TD1|TD2|TD3|MRVA|MRVB)$")


class Base64Request(BaseModel):
    image: str = Field(..., description="Изображение в base64 (можно data URL)")


def _response(rec) -> dict:
    if rec.result is None:
        raise HTTPException(422, detail={"error": "mrz_not_found",
                                         "message": "MRZ на изображении не найдена",
                                         "attempts": rec.attempts,
                                         "elapsed_ms": rec.elapsed_ms})
    out = rec.result.to_dict()
    out["meta"] = {
        "roi": dict(zip(("x", "y", "width", "height"), rec.roi)) if rec.roi else None,
        "rotation": rec.rotation,
        "attempts": rec.attempts,
        "elapsed_ms": rec.elapsed_ms,
    }
    return out


async def _recognize_bytes(data: bytes) -> dict:
    if not data:
        raise HTTPException(400, detail={"error": "empty_image", "message": "Пустой файл"})
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, detail={"error": "too_large",
                                         "message": f"Файл больше {MAX_UPLOAD} байт"})
    try:
        gray = load_image(data)
    except ImageError as e:
        raise HTTPException(400, detail={"error": "bad_image", "message": str(e)}) from e
    rec = await run_in_threadpool(recognize, gray)
    return _response(rec)


@app.get("/health")
def health() -> dict:
    try:
        tess = str(pytesseract.get_tesseract_version())
    except Exception:  # noqa: BLE001
        raise HTTPException(503, detail={"status": "down", "error": "tesseract_unavailable"})
    return {"status": "ok", "tesseract": tess}


@app.post("/api/v1/mrz/recognize", summary="Распознать MRZ на изображении (multipart)")
async def recognize_upload(file: UploadFile = File(...)) -> dict:
    data = await file.read(MAX_UPLOAD + 1)
    return await _recognize_bytes(data)


@app.post("/api/v1/mrz/recognize/base64", summary="Распознать MRZ на изображении (base64 JSON)")
async def recognize_base64(req: Base64Request) -> dict:
    payload = req.image.split(",", 1)[1] if req.image.startswith("data:") else req.image
    try:
        data = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(400, detail={"error": "bad_base64", "message": "Некорректный base64"}) from e
    return await _recognize_bytes(data)


@app.post("/api/v1/mrz/parse", summary="Разобрать и проверить готовые строки MRZ")
def parse(req: ParseRequest) -> dict:
    try:
        return parse_lines(req.lines, req.format).to_dict()
    except ValueError as e:
        raise HTTPException(422, detail={"error": "bad_mrz", "message": str(e)}) from e
