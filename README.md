# MRZ Recognition Service

A REST service that recognizes the Machine Readable Zone (MRZ) of travel documents
per ICAO 9303: passports (TD3), ID cards (TD1, TD2) and visas (MRV-A, MRV-B).

Stack: Python 3.12 · FastAPI · OpenCV (MRZ zone detection) · Tesseract 5 (OCR).

## Running

A prebuilt image (linux/amd64, linux/arm64) is published to GitHub Container Registry:

```bash
docker run --rm -p 8000:8000 ghcr.io/302-digital/mrzreader:latest
```

Build locally:

```bash
docker build --target runtime -t mrzreader .
docker run --rm -p 8000:8000 mrzreader
```

The number of uvicorn workers is set by `WEB_CONCURRENCY` (default 2).

### Image and CI

`.github/workflows/docker.yml`:

1. **test** builds the `test` stage and runs pytest and the benchmark with a real Tesseract.
2. **image** builds the `runtime` stage for amd64 and arm64 and pushes it to `ghcr.io/302-digital/mrzreader`.
   Tags: `latest` (main), `sha-<commit>`, and `X.Y.Z` and `X.Y` for `vX.Y.Z` git tags.
3. **smoke** runs the published image and recognizes `samples/clean.jpg`.

Pull requests run only `test`.

## API

The OpenAPI 3.1 specification is committed as [`openapi.json`](openapi.json) and served
by the running service at `/openapi.json`, with Swagger UI at `/docs` and ReDoc at `/redoc`.
It describes every response body and error. Regenerate it after changing the API
(a test fails if it is stale):

```bash
uv run python -m scripts.export_openapi
```

The API version in the specification is taken from `pyproject.toml`; CI refuses a
`vX.Y.Z` tag that does not match it.

| Method | Path | What it does |
|---|---|---|
| `POST` | `/api/v1/mrz/recognize` | Image (`multipart/form-data`, field `file`) → MRZ |
| `POST` | `/api/v1/mrz/recognize/base64` | `{"image": "<base64 or data URL>"}` → MRZ |
| `POST` | `/api/v1/mrz/parse` | `{"lines": [...], "format": null}` → parse and validate ready MRZ lines |
| `GET`  | `/health` | Readiness check (Tesseract is available) |

```bash
curl -F file=@samples/clean.jpg http://localhost:8000/api/v1/mrz/recognize
```

Response:

```json
{
  "format": "TD3",
  "valid": true,
  "score": 1.0,
  "lines": ["P<RUSIVANOV<<IVAN<<<<<<<<<<<<<<<<<<<<<<<<<<<",
            "7512345672RUS8503150M3001019<<<<<<<<<<<<<<06"],
  "fields": {
    "document_code": "P", "issuing_country": "RUS",
    "surname": "IVANOV", "given_names": "IVAN",
    "document_number": "751234567", "nationality": "RUS",
    "birth_date": "1985-03-15", "sex": "M", "expiry_date": "2030-01-01",
    "personal_number": "", "...": "..."
  },
  "checks": {"document_number": true, "birth_date": true, "expiry_date": true,
             "personal_number": true, "composite": true},
  "corrections": [],
  "meta": {"roi": {"x": 16, "y": 778, "width": 1133, "height": 122},
           "rotation": 0, "attempts": 3, "elapsed_ms": 327}
}
```

- `valid` means every check digit matched; `score` is the share that matched.
  The name line has no check digits: with `valid=true` the document number, dates
  and nationality are reliable, but the name should still be verified.
- `corrections` lists automatic fixes of OCR confusions (`O↔0`, `I↔1`, `B↔8`, ...)
  in the document number. A fix is applied only when exactly one candidate with
  the fewest swaps matches the check digit.
- Every error has the same shape: `{"detail": {"error": "<code>", "message": "..."}}`.

| Status | `error` | When |
|---|---|---|
| 400 | `empty_image`, `bad_image`, `bad_base64` | The image is empty, cannot be decoded, or is not valid base64 |
| 413 | `too_large` | Over `MRZ_MAX_UPLOAD_BYTES` or `MRZ_MAX_IMAGE_PIXELS` |
| 422 | `mrz_not_found` | No MRZ in the image (also returns `attempts`, `elapsed_ms`) |
| 422 | `bad_mrz` | `/parse`: the lines match no MRZ format |
| 422 | `validation_error` | Malformed request; `errors` lists the fields |
| 503 | `tesseract_unavailable` | `/health`: Tesseract is not available |

## How it works

1. Apply EXIF orientation and convert to grayscale.
2. Find the MRZ zone: blackhat → Sobel gradient → morphology → horizontally
   elongated contours; the block skew is corrected.
3. OCR three variants of the crop (original, median-filtered, Otsu-binarized)
   with an `A-Z0-9<` whitelist.
4. Parse: detect the format from the data line, normalize line length,
   right-align the tail holding the check digits, and vote per character
   on the name line.
5. If nothing is found, try the bottom 40% of the image, the whole image,
   then a 180° rotation.

## Configuration (env)

| Variable | Default | |
|---|---|---|
| `MRZ_MAX_UPLOAD_BYTES` | `10485760` | Upload size limit |
| `MRZ_MAX_IMAGE_PIXELS` | `50000000` | Decompression bomb protection |
| `MRZ_TESS_LANG` | `eng` | Tesseract model |

**For production**, use a Tesseract model trained on the OCR-B (MRZ) font: put the
`.traineddata` file into `/usr/share/tesseract-ocr/5/tessdata/` and set
`MRZ_TESS_LANG`. The stock `eng` model reads digits well but is weaker on
letters and `<` in real photos.

## Tests and benchmark

```bash
uv run pytest                                          # without Tesseract: parser and API validation only
docker build --target test -t mrzreader:test . && docker run --rm mrzreader:test   # full suite, with OCR
docker run --rm mrzreader:test python -m scripts.bench   # robustness on synthetic images
```

Synthetic benchmark (40 images: ±6° skew, blur, noise, JPEG q60, DejaVu Mono
font instead of OCR-B): 30/40 with all fields correct, median 0.3 s.
Every miss is either in the name line or reported as `valid=false`;
no "valid" response had a wrong document number or date.
