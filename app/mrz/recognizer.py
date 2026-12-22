"""MRZ zone detection in an image (OpenCV) and OCR (Tesseract)."""

from __future__ import annotations

import io
import os
import re
import subprocess
import time
import warnings
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps

from .parser import MRZResult, find_mrz, merge_results
from .visual import read_visual

Image.MAX_IMAGE_PIXELS = int(os.getenv("MRZ_MAX_IMAGE_PIXELS", 50_000_000))

TESS_CMD = os.getenv("MRZ_TESS_CMD", "tesseract")
TESS_LANG = os.getenv("MRZ_TESS_LANG", "eng")  # an mrz/ocrb traineddata model can be used
TESS_TIMEOUT = float(os.getenv("MRZ_TESS_TIMEOUT", 20))
TESS_ARGS = ["--oem", "1", "--psm", "6",
             "-c", "tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<"]
WORK_HEIGHT = 800
WORK_MAX_WIDTH = 4000     # caps the detection copy for very wide images
OCR_WIDTH = 1600
OCR_MAX_HEIGHT = 2400     # caps the upscaled crop for very tall regions
MIN_SIDE = 50             # an MRZ cannot fit in fewer pixels
MAX_ASPECT = 20           # passport pages are ~1.4:1; 20:1 is already absurd


class ImageError(ValueError):
    def __init__(self, message: str, too_large: bool = False):
        super().__init__(message)
        self.too_large = too_large


@dataclass
class Recognition:
    result: MRZResult | None
    roi: tuple[int, int, int, int] | None  # x, y, w, h in source image coordinates
    rotation: int
    attempts: int
    elapsed_ms: int
    angle: float = 0.0        # skew of the MRZ block, degrees
    precise: bool = False     # roi is the detected MRZ block, not a fallback area
    visual: dict | None = None


def load_image(data: bytes) -> np.ndarray:
    try:
        with warnings.catch_warnings():
            # Pillow only warns between 1x and 2x MAX_IMAGE_PIXELS: make it an error
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data))
            img = ImageOps.exif_transpose(img).convert("L")
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as e:
        raise ImageError("Image has too many pixels", too_large=True) from e
    except Exception as e:  # noqa: BLE001
        raise ImageError("Cannot read the image") from e
    w, h = img.size
    # Every later step rescales to a fixed size, so extreme proportions would blow up
    # one side (a 20000x1 strip becomes gigabytes). Reject what cannot be a document.
    if min(w, h) < MIN_SIDE or max(w, h) > MAX_ASPECT * min(w, h):
        raise ImageError("The image is too small or too narrow to contain an MRZ")
    return np.array(img)


Region = tuple[tuple[int, int, int, int], float]  # (x, y, w, h), skew angle in degrees


def _box_angle(contour: np.ndarray) -> float:
    # The minAreaRect angle convention differs between OpenCV versions,
    # so normalize to (-45, 45]: the MRZ block is always horizontal.
    a = cv2.minAreaRect(contour)[2]
    return float(-((-a + 45) % 90 - 45))


def find_mrz_regions(gray: np.ndarray, max_regions: int = 3) -> list[Region]:
    """MRZ zone candidates: a dense, horizontally elongated block of dark characters.

    Classic pipeline: blackhat -> X gradient -> closing -> Otsu.
    Returns rectangles in gray coordinates and the block skew angle.
    """
    h, w = gray.shape
    scale = min(WORK_HEIGHT / h, WORK_MAX_WIDTH / w)
    small = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))))
    sh, sw = small.shape

    small = cv2.GaussianBlur(small, (3, 3), 0)
    rect_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(13, sw // 40), 5))
    sq_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(21, sw // 25), max(21, sw // 25)))

    blackhat = cv2.morphologyEx(small, cv2.MORPH_BLACKHAT, rect_k)
    grad = np.absolute(cv2.Sobel(blackhat, cv2.CV_32F, 1, 0, ksize=-1))
    grad = (255 * (grad - grad.min()) / max(1e-6, grad.max() - grad.min())).astype("uint8")
    grad = cv2.morphologyEx(grad, cv2.MORPH_CLOSE, rect_k)
    _, thresh = cv2.threshold(grad, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, sq_k)
    thresh = cv2.erode(thresh, None, iterations=2)

    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        x, y, bw, bh = cv2.boundingRect(c)
        if bw < sw * 0.4 or bh < 10 or bw / bh < 2.5:
            continue
        # margin so the edge characters are not cut off
        px, py = int(bw * 0.04), int(bh * 0.15)
        x0, y0 = max(0, x - px), max(0, y - py)
        x1, y1 = min(sw, x + bw + px), min(sh, y + bh + py)
        boxes.append((bw * bh, (x0, y0, x1 - x0, y1 - y0), _box_angle(c)))
    # prefer large blocks near the bottom (the MRZ is usually at the bottom)
    boxes.sort(key=lambda b: (b[1][1] + b[1][3]) * b[0], reverse=True)
    inv = 1 / scale
    return [(tuple(int(v * inv) for v in b), a) for _, b, a in boxes[:max_regions]]


def _crop(img: np.ndarray, box: tuple[int, int, int, int], angle: float) -> np.ndarray:
    """Crop the region after rotating the image around its center."""
    x, y, w, h = box
    if abs(angle) < 0.3:
        return img[y:y + h, x:x + w]
    cx, cy = x + w / 2, y + h / 2
    m = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
    rotated = cv2.warpAffine(img, m, (img.shape[1], img.shape[0]),
                             flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    # after rotation the block gets shorter, so crop by its projected height
    pad_y = int(abs(np.sin(np.radians(angle))) * w / 2)
    y0, y1 = max(0, y + pad_y - 4), min(img.shape[0], y + h - pad_y + 4)
    return rotated[y0:y1, x:x + w]


def _prepare(crop: np.ndarray) -> list[np.ndarray]:
    """Resize for Tesseract; variants: original, denoised, binarized."""
    h, w = crop.shape
    if w < OCR_WIDTH:
        f = min(OCR_WIDTH / w, OCR_MAX_HEIGHT / h)
        if f > 1:
            crop = cv2.resize(crop, (int(w * f), int(h * f)), interpolation=cv2.INTER_CUBIC)
    crop = cv2.copyMakeBorder(crop, 20, 20, 20, 20, cv2.BORDER_REPLICATE)
    denoised = cv2.medianBlur(crop, 5)
    _, binary = cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    return [crop, denoised, binary]


class OCRError(RuntimeError):
    pass


def tesseract_version() -> str:
    """Tesseract version, e.g. "5.5.0"; raises OCRError if it cannot be run."""
    try:
        out = subprocess.run([TESS_CMD, "--version"], capture_output=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError) as e:
        raise OCRError("Tesseract is not available") from e
    m = re.search(r"tesseract\s+v?(\S+)", (out.stdout + out.stderr).decode(errors="replace"))
    return m.group(1) if m else "unknown"


def _ocr(img: np.ndarray) -> list[str]:
    """Run Tesseract fully in memory: the image goes in via stdin and the text
    comes back via stdout, so neither the image nor the read MRZ touch the disk."""
    ok, png = cv2.imencode(".png", img)
    if not ok:
        return []
    try:
        out = subprocess.run([TESS_CMD, "stdin", "stdout", "-l", TESS_LANG, *TESS_ARGS],
                             input=png.tobytes(), capture_output=True,
                             timeout=TESS_TIMEOUT, check=True)
    except (OSError, subprocess.SubprocessError) as e:
        raise OCRError("Tesseract failed") from e
    text = out.stdout.decode("utf-8", errors="replace")
    return [ln for ln in text.splitlines() if ln.strip()]


def recognize(gray: np.ndarray) -> Recognition:
    t0 = time.monotonic()
    best: MRZResult | None = None
    best_roi, best_rot, attempts = None, 0, 0
    best_angle, best_precise = 0.0, False

    for rotation in (0, 180):
        img = gray if rotation == 0 else cv2.rotate(gray, cv2.ROTATE_180)
        h, w = img.shape
        regions = find_mrz_regions(img)
        detected = len(regions)
        # fallbacks: the bottom part and the whole image
        regions += [((0, int(h * 0.6), w, h - int(h * 0.6)), 0.0), ((0, 0, w, h), 0.0)]
        for index, ((x, y, rw, rh), angle) in enumerate(regions):
            crop = _crop(img, (x, y, rw, rh), angle)
            if crop.size == 0:
                continue
            reads = []
            for variant in _prepare(crop):
                attempts += 1
                res = find_mrz(_ocr(variant))
                if res:
                    reads.append(res)
            if not reads:
                continue
            res = merge_results(reads)
            if best is None or res.score > best.score:
                best, best_roi, best_rot = res, (x, y, rw, rh), rotation
                best_angle, best_precise = angle, index < detected
            if best.valid:
                return Recognition(best, best_roi, best_rot, attempts,
                                   int((time.monotonic() - t0) * 1000), best_angle, best_precise)
        if best is not None and best.score >= 0.5:
            break  # a plausible MRZ was found, no need to flip

    return Recognition(best, best_roi, best_rot, attempts, int((time.monotonic() - t0) * 1000),
                       best_angle, best_precise)


def add_visual(gray: np.ndarray, rec: Recognition) -> Recognition:
    """Read the visual zone of a passport page into `rec.visual`.

    Best effort: these fields are extras, so an OCR failure here leaves them empty
    instead of failing a request whose MRZ was read.
    """
    if rec.result is None:
        return rec
    t0 = time.monotonic()
    try:
        rec.visual = read_visual(gray, rec.result, rec.roi, rec.rotation, rec.angle, rec.precise,
                                 TESS_CMD, TESS_TIMEOUT)
    except OCRError:
        rec.visual = None
    rec.elapsed_ms += int((time.monotonic() - t0) * 1000)
    return rec
