# MRZ Recognition Service

REST-сервис распознавания машиночитаемой зоны (MRZ) документов по ICAO 9303:
паспорта (TD3), ID-карты (TD1, TD2), визы (MRV-A, MRV-B).

Стек: Python 3.12 · FastAPI · OpenCV (поиск зоны MRZ) · Tesseract 5 (OCR).

## Запуск

Готовый образ (linux/amd64, linux/arm64) публикуется в GitHub Container Registry:

```bash
docker run --rm -p 8000:8000 ghcr.io/302-digital/mrzreader:latest
```

Сборка локально:

```bash
docker build --target runtime -t mrzreader .
docker run --rm -p 8000:8000 mrzreader
```

Число воркеров uvicorn — `WEB_CONCURRENCY` (по умолчанию 2).

### Образ и CI

`.github/workflows/docker.yml`:

1. **test** — собирает стадию `test` и гоняет pytest и бенчмарк с настоящим Tesseract.
2. **image** — собирает стадию `runtime` под amd64 и arm64 и пушит в `ghcr.io/302-digital/mrzreader`.
   Теги: `latest` (main), `sha-<коммит>`, `X.Y.Z` и `X.Y` для git-тегов `vX.Y.Z`.
3. **smoke** — запускает опубликованный образ и распознаёт `samples/clean.jpg`.

На pull request выполняется только `test`.

Swagger UI: http://localhost:8000/docs

## API

| Метод | Путь | Что делает |
|---|---|---|
| `POST` | `/api/v1/mrz/recognize` | Изображение (`multipart/form-data`, поле `file`) → MRZ |
| `POST` | `/api/v1/mrz/recognize/base64` | `{"image": "<base64 или data URL>"}` → MRZ |
| `POST` | `/api/v1/mrz/parse` | `{"lines": [...], "format": null}` → разбор и проверка готовых строк |
| `GET`  | `/health` | Проверка готовности (Tesseract доступен) |

```bash
curl -F file=@samples/clean.jpg http://localhost:8000/api/v1/mrz/recognize
```

Ответ:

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

- `valid` — все контрольные цифры сошлись; `score` — доля сошедшихся.
  Строку с именем контрольные цифры не защищают: при `valid=true` номер, даты
  и гражданство надёжны, имя стоит сверять.
- `corrections` — автоисправления путаниц OCR (`O↔0`, `I↔1`, `B↔8`…) в номере
  документа: принимаются, только если вариант с минимумом замен единственный
  и сходится с контрольной цифрой.
- Ошибки: `400 bad_image | empty_image | bad_base64`, `413 too_large`,
  `422 mrz_not_found | bad_mrz`.

## Как работает

1. EXIF-ориентация, перевод в серый.
2. Поиск зоны MRZ: blackhat → градиент Собеля → морфология → контуры,
   вытянутые по горизонтали; угол наклона блока выравнивается.
3. OCR трёх вариантов кропа (исходный, медианный фильтр, бинаризация Otsu)
   с белым списком `A-Z0-9<`.
4. Разбор: определение формата по строке данных, нормализация длины,
   выравнивание хвоста с контрольными цифрами, посимвольное голосование по
   строке имени.
5. Если не нашли — нижние 40% кадра, весь кадр, затем поворот на 180°.

## Настройки (env)

| Переменная | По умолчанию | |
|---|---|---|
| `MRZ_MAX_UPLOAD_BYTES` | `10485760` | Лимит размера файла |
| `MRZ_MAX_IMAGE_PIXELS` | `50000000` | Защита от decompression bomb |
| `MRZ_TESS_LANG` | `eng` | Модель Tesseract |

**Для продакшена** стоит подложить модель Tesseract, обученную на шрифте OCR-B
(MRZ): положить `.traineddata` в `/usr/share/tesseract-ocr/5/tessdata/` и
выставить `MRZ_TESS_LANG`. Стандартная `eng` неплохо читает цифры, но хуже —
буквы и `<` на реальных снимках.

## Тесты и бенчмарк

```bash
uv run pytest                                          # без Tesseract: только парсер и API-валидация
docker build --target test -t mrzreader:test . && docker run --rm mrzreader:test   # полный набор, с OCR
docker run --rm mrzreader:test python -m scripts.bench   # устойчивость на синтетике
```

Синтетический бенчмарк (40 изображений: наклон ±6°, блюр, шум, JPEG q60,
шрифт DejaVu Mono вместо OCR-B): 30/40 с полностью верными полями,
медиана 0,3 с. Все неточности — в строке имени или `valid=false`;
ни одного «валидного» ответа с неверным номером или датой.
