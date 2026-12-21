"""Write the OpenAPI specification to openapi.json (or check it is up to date).

    uv run python -m scripts.export_openapi           # regenerate openapi.json
    uv run python -m scripts.export_openapi --check   # exit 1 if it is stale
"""
import json
import sys
from pathlib import Path

from app.main import app

PATH = Path(__file__).resolve().parent.parent / "openapi.json"


def render() -> str:
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    spec = render()
    if "--check" in sys.argv:
        if not PATH.exists() or PATH.read_text() != spec:
            print("openapi.json is stale: run `uv run python -m scripts.export_openapi`")
            return 1
        print("openapi.json is up to date")
        return 0
    PATH.write_text(spec)
    print(f"wrote {PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
