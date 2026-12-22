# MRZ Recognition Service

[![CI](https://github.com/302-digital/mrzreader/actions/workflows/docker.yml/badge.svg?branch=main)](https://github.com/302-digital/mrzreader/actions/workflows/docker.yml)
[![Security](https://github.com/302-digital/mrzreader/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/302-digital/mrzreader/actions/workflows/security.yml)
[![CodeQL](https://github.com/302-digital/mrzreader/actions/workflows/codeql.yml/badge.svg?branch=main)](https://github.com/302-digital/mrzreader/actions/workflows/codeql.yml)
[![Version](https://img.shields.io/github/v/tag/302-digital/mrzreader?sort=semver&label=version)](https://github.com/302-digital/mrzreader/tags)
[![Image](https://img.shields.io/badge/image-ghcr.io%2F302--digital%2Fmrzreader-2496ED?logo=docker&logoColor=white)](https://github.com/302-digital/mrzreader/pkgs/container/mrzreader)
[![Platforms](https://img.shields.io/badge/platforms-linux%2Famd64%20%7C%20linux%2Farm64-555)](https://github.com/302-digital/mrzreader/pkgs/container/mrzreader)
[![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![OpenAPI](https://img.shields.io/badge/OpenAPI-3.1-6BA539?logo=openapiinitiative&logoColor=white)](openapi.json)
[![ICAO 9303](https://img.shields.io/badge/ICAO%209303-TD1%20%7C%20TD2%20%7C%20TD3%20%7C%20MRV-0A66C2)](#api)
[![Widget languages](https://img.shields.io/badge/widget-en%20%7C%20ru%20%7C%20tr%20%7C%20ar-8A2BE2)](#languages)

A REST service that recognizes the Machine Readable Zone (MRZ) of travel documents
per ICAO 9303: passports (TD3), ID cards (TD1, TD2) and visas (MRV-A, MRV-B).
For passports it also reads the printed fields the MRZ does not carry (place of birth,
date of issue, issuing authority) and computes age, expiry status and country names.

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
The service writes nothing to disk, so it can run with a read-only root file system:

```bash
docker run --rm --read-only -p 8000:8000 ghcr.io/302-digital/mrzreader:latest
```

## Embedding the scanner in a web app

The scanner is a web component, `<mrz-scanner>`, served by the service at
`/widget/mrz-scanner.js`. It shows the camera with a document-shaped guide frame and a
highlighted MRZ band, crops each frame to the guide, sends it for recognition and reports
the result as a DOM event. It works in any framework (React, Vue, Angular, plain HTML),
and its styles are isolated in a shadow root.

```html
<script type="module" src="https://mrz.example.com/widget/mrz-scanner.js"></script>

<mrz-scanner endpoint="/api/mrz/recognize" document="passport" auto-scan stop-on-result></mrz-scanner>

<script type="module">
  const scanner = document.querySelector("mrz-scanner");
  scanner.addEventListener("mrz-result", (e) => {
    if (e.detail.valid) fillForm(e.detail.fields);   // same body as POST /api/v1/mrz/recognize
  });
  scanner.start();                                    // or let the user press "Start camera"
</script>
```

**Call the API through your backend.** Point `endpoint` at a route of your own app that
checks the user, limits the rate and forwards the multipart request to the MRZ service on
the internal network. The MRZ API sends no CORS headers on purpose, so browsers cannot
call it from other sites. Ready-made examples:

- [`examples/proxy-server.mjs`](examples/proxy-server.mjs): a Node backend (no
  dependencies) serving [`examples/embed.html`](examples/embed.html), a check-in form that
  opens the scanner in a dialog and fills itself in.
  Run `MRZ_URL=http://localhost:8000 node examples/proxy-server.mjs` and open http://localhost:3000.
- [`examples/nginx.conf`](examples/nginx.conf): the same with nginx.

The widget script itself is public: it is sent with `Access-Control-Allow-Origin: *`, so
pages on any domain can load it as a module. You can also serve it from your own domain
(see the nginx example) or copy the file into your app.

| Attribute | |
|---|---|
| `endpoint` | Your recognition route. Default: this service's own `/api/v1/mrz/recognize` |
| `document` | `passport` or `id`; fixes the guide shape and hides the type switch |
| `auto-scan` | Scan continuously once the camera is on, until all check digits match |
| `autostart` | Start the camera when the element is attached |
| `stop-on-result` | Release the camera after a valid result |
| `no-upload` | Hide the "Upload image" button |
| `frameless` | The viewfinder takes the shape of the document and is the whole widget: no margins, the area outside the MRZ band is slightly dimmed and the controls float over the video |
| `credentials` | `fetch` credentials mode: `same-origin` (default), `include`, `omit` |
| `max-attempts` | Auto-scan attempts before giving up (default 30) |
| `lang` | UI language; see [Languages](#languages) |

| Property / method | |
|---|---|
| `headers` | Object, or (async) function returning one, added to each request (e.g. a CSRF token) |
| `texts` | Overrides for any UI string, merged over the current language |
| `language` | Read-only: the language in use (`en`, `ru`, `tr`, `ar`) |
| `start()`, `stop()` | Turn the camera on and off |
| `scan()`, `scanFile(file)` | Recognize one camera frame or an image; resolve to the result or `null` |
| `reset()` | Clear the status line |

| Event | `detail` |
|---|---|
| `mrz-result` | The API response: `valid`, `fields`, `checks`, `lines`, ... |
| `mrz-error` | `{ status, error, message }` |
| `mrz-camera` | `{ state: "started" \| "stopped" \| "error", error? }` |

### Languages

The widget speaks English, Russian, Turkish and Arabic. It picks the language from the
nearest `lang` attribute: the element itself, then its ancestors, then `<html lang>`.
Only the primary subtag counts (`ru-RU` → `ru`), and any other language falls back to
English. It follows changes at runtime, so an app that switches `<html lang>` switches the
scanner too. Arabic turns the controls right-to-left; the guide frame and the MRZ stay
left-to-right.

```html
<html lang="tr">                              <!-- the scanner is in Turkish -->
<mrz-scanner lang="ar"></mrz-scanner>         <!-- this one is in Arabic regardless -->
```

To change some strings, or to add a language, set `texts`; keys missing from it come from
the current language (see `LOCALES.en` in the script for the full list):

```js
scanner.texts = { scan: "Scan passport", errors: { rate_limited: "Slow down a little" } };
```

Server error codes (`too_large`, `rate_limited`, ...) are shown in the widget's language;
unknown codes show the server's message.

Theme it with CSS custom properties (`--mrz-accent`, `--mrz-ok`, `--mrz-warn`, `--mrz-error`,
`--mrz-text`, `--mrz-muted`, `--mrz-surface`, `--mrz-border`, `--mrz-radius`,
`--mrz-aspect-ratio`) or `::part(viewfinder | guide | band | controls | button | status)`.
In `frameless` mode `--mrz-radius` defaults to `0` and `--mrz-dim` sets the dimming colour
outside the MRZ band.

Browsers allow the camera only over HTTPS or on `localhost`. In a mobile app's WebView the
camera permission must also be granted by the native app.

## Demo page

http://localhost:8000/demo/ (add `?lang=ru`, `tr` or `ar`) is the same component with a result table: every field, which
check digits matched and any OCR corrections. It loads nothing from other origins and is
served with a strict Content Security Policy.

Set `MRZ_DEMO_ENABLED=false` to turn the demo off, and `MRZ_WIDGET_ENABLED=false` to stop
serving the widget (which also turns off the demo).

## Privacy

The service returns the decoded data and keeps nothing:

- Images are decoded in memory. Tesseract gets each crop through stdin and returns the
  text through stdout, so neither the image nor the read MRZ ever touch the disk.
  A test checks this, and CI runs the published image with `--read-only`.
- Nothing is logged except the access log line (method, path, status).
- Validation errors never echo the submitted values back.
- API responses carry `Cache-Control: no-store`.
- The demo page keeps frames only in browser memory until they are sent.

Run the container hardened, the same way CI runs the published image:

```bash
docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges --memory 1g \
  -p 8000:8000 ghcr.io/302-digital/mrzreader:latest
```

## Security checks

| Check | Tool | When | Blocks |
|---|---|---|---|
| OS and Python CVEs in the image, secrets baked into it | Trivy | every build, before publishing | HIGH/CRITICAL with a fix available |
| CVEs in the published `latest` image | Trivy | nightly | same; all HIGH/CRITICAL go to the Security tab |
| Python dependencies (`uv.lock`) | pip-audit | every push, nightly | any known vulnerability |
| Code (service and widget) | CodeQL, `security-extended` | every push, weekly | findings in the Security tab |
| API against its own spec | Schemathesis | every build | 5xx, undocumented status, schema mismatch |
| Hostile images: corrupt, truncated, pixel bombs, extreme sizes and formats | pytest | every build | any 5xx or a request over 30 s |
| Passport data in logs, stdout or error responses | pytest | every build | any leak |
| Images or MRZ text written to disk | pytest, read-only container | every build | any write |
| Secrets in git history | gitleaks | every push, nightly | any finding |
| GitHub Actions workflows | zizmor | every push, nightly | any finding |
| Dependency updates (Python, base images, actions) | Dependabot | weekly | opens PRs |

Actions, base images and scanner images are pinned by commit SHA or digest, so a moved tag
cannot change what runs. Scanner versions and dev tools are locked in `uv.lock` or pinned
by digest in the workflows (Dependabot does not update the digests in workflow `env`).

Accepted exceptions, each listed with its reason in the workflow and removed when a fix ships:

| Advisory | Package | Why it is ignored |
|---|---|---|
| CVE-2026-137940 | Pillow 13.0.0 | A crash in `ImageMath` divide/modulo; the service never calls `ImageMath`, and no fixed release exists yet |

Not covered by these checks and still worth doing: branch protection on `main` that requires
the `docker`, `security` and `codeql` checks, GitHub secret scanning with push protection,
and Dependabot alerts (repository settings, done by an admin); no outbound network for the
container in production; and a review of the personal data processing against the law
that applies to you (152-FZ, GDPR, KVKK).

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
| `POST` | `/api/v1/mrz/recognize` | Image (`multipart/form-data`, field `file`) → MRZ. `?visual=false` skips the printed fields |
| `POST` | `/api/v1/mrz/recognize/base64` | `{"image": "<base64 or data URL>", "visual": true}` → MRZ |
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
  "derived": {
    "document_type": "passport", "issuing_country_name": "Russian Federation",
    "nationality_name": "Russian Federation", "age": 41, "is_adult": true,
    "expired": false, "days_until_expiry": 1106, "names_truncated": false
  },
  "checks": {"document_number": true, "birth_date": true, "expiry_date": true,
             "personal_number": true, "composite": true},
  "corrections": [],
  "visual": {
    "place_of_birth": {"value": "MOSCOW", "confidence": 0.96},
    "issue_date": {"value": "2020-01-02", "raw": "02 JAN 2020", "confidence": 0.93},
    "authority": {"value": "MFA 77001", "confidence": 0.91}
  },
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
  It also reports fillers misread as `K`, `C` or `G` that were dropped from the end
  of a name (`field` is `surname` or `given_names`): a tail of three or more such
  letters, or a single one between the name and the filler (`IVAN<K<<<<`). No check
  digit covers the name, so treat these entries as a prompt to compare with the page.
- `derived` is computed from the MRZ fields and the server's date, nothing in it is read
  from the image. A value that depends on a date is `null` when that date's check digit
  failed. `names_truncated` tells that the name did not fit into the MRZ (39 characters
  in a passport) and was cut off there.
- `visual` holds the printed fields the MRZ does not carry, for passports only (`null`
  for other documents and with `visual=false`). **The MRZ is the only source for
  everything it contains**: nothing read from the page ever replaces an MRZ field or
  changes `valid`. These fields have no check digit, so each comes with an OCR
  `confidence`, and a doubtful reading is returned as `null` rather than as a guess.
  The date of issue is accepted only between the date of birth and the date of expiry.
- Every error has the same shape: `{"detail": {"error": "<code>", "message": "..."}}`.

| Status | `error` | When |
|---|---|---|
| 400 | `empty_image`, `bad_image`, `bad_base64` | The image is empty, cannot be decoded, or is not valid base64 |
| 413 | `too_large` | Over `MRZ_MAX_UPLOAD_BYTES` or `MRZ_MAX_IMAGE_PIXELS` |
| 422 | `mrz_not_found` | No MRZ in the image (also returns `attempts`, `elapsed_ms`) |
| 422 | `bad_mrz` | `/parse`: the lines match no MRZ format |
| 422 | `validation_error` | Malformed request; `errors` lists the fields |
| 503 | `tesseract_unavailable` | Tesseract is not available or failed |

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
6. For a passport, crop the page above the MRZ (its place follows from the MRZ box),
   even out the lighting and the security background, and run one plain English OCR
   pass. Fields are found by their English captions (`Place of birth`, `Date of issue`,
   `Authority`); the value is the text right under or after the caption. Without a
   readable caption the date of issue is still found as the one date on the page that
   is not in the MRZ.

The printed fields are read in English only. Passports whose captions are not in
English give `null` for place of birth and authority. This pass was tuned on synthetic
pages, not on a set of real passports: measure it on your own documents before relying
on it.

## Configuration (env)

| Variable | Default | |
|---|---|---|
| `MRZ_MAX_UPLOAD_BYTES` | `10485760` | Upload size limit |
| `MRZ_MAX_IMAGE_PIXELS` | `50000000` | Decompression bomb protection |
| `MRZ_TESS_LANG` | `eng` | Tesseract model for the MRZ |
| `MRZ_VISUAL_LANG` | `eng` | Tesseract model for the printed fields |
| `MRZ_TESS_TIMEOUT` | `20` | Seconds before one Tesseract pass is aborted |
| `MRZ_DEMO_ENABLED` | `true` | Serve the demo page at `/demo/` |
| `MRZ_WIDGET_ENABLED` | `true` | Serve the `<mrz-scanner>` widget at `/widget/` |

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
