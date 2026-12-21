"""Robustness mini-benchmark on synthetic images: skew, blur, noise, JPEG.

Run: docker run --rm mrzreader:test python -m scripts.bench
"""
import io
import random
import statistics

from PIL import Image, ImageFilter

from app.mrz.parser import parse_lines
from app.mrz.recognizer import load_image, recognize
from tests.test_api import make_td3, render_document

PEOPLE = [("SMIRNOVA", "OLGA<SERGEEVNA", "4509876543"), ("KUZNETSOV", "DMITRY", "1234567890"),
          ("LEE", "JI<HOON", "M12345678"), ("MUELLER", "HANS", "C01X00T47")]
KEYS = ("surname", "given_names", "document_number", "birth_date", "expiry_date")


def degrade(img: Image.Image, rnd: random.Random) -> Image.Image:
    img = img.filter(ImageFilter.GaussianBlur(1.2)).resize((1000, 750))
    px = img.load()
    for _ in range(20000):
        px[rnd.randrange(img.width), rnd.randrange(img.height)] = rnd.randrange(256)
    return img


def main() -> None:
    rnd = random.Random(1)
    ok = total = 0
    times = []
    for rot in (-6, -3, 0, 3, 6):
        for noisy in (False, True):
            for s, g, n in PEOPLE:
                lines = make_td3(surname=s, given=g, number=n)
                want = parse_lines(lines).fields
                img = Image.open(io.BytesIO(render_document(lines, rotate=rot)))
                if noisy:
                    img = degrade(img, rnd)
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=60)
                r = recognize(load_image(buf.getvalue()))
                times.append(r.elapsed_ms)
                good = r.result is not None and r.result.valid and \
                    all(r.result.fields.get(k) == want[k] for k in KEYS)
                total += 1
                ok += good
                if not good:
                    got = r.result and {k: r.result.fields.get(k) for k in KEYS}
                    print(f"FAIL rot={rot} noisy={noisy} {s}: valid={r.result and r.result.valid} {got}")
    print(f"{ok}/{total} recognized correctly; time: median {statistics.median(times):.0f} ms, "
          f"max {max(times)} ms")


if __name__ == "__main__":
    main()
