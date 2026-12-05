"""
Export the FastAPI OpenAPI schema to backend/openapi.json (S-006, D-017).

Runs offline: placeholder settings, never reads backend/.env, no DB or API calls.
Usage (from backend/): python scripts/export_openapi.py [--check]
--check exits 1 if the committed file is out of date (used by CI).
"""
import json
import os
import pathlib
import sys

BACKEND = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ["DATABASE_URL"] = "postgresql://placeholder:placeholder@127.0.0.1:1/placeholder"
os.environ.setdefault("ANTHROPIC_API_KEY", "")

from app import config  # noqa: E402

config.Settings.model_config["env_file"] = None
config.get_settings.cache_clear()

from main import app  # noqa: E402

OUT = BACKEND / "openapi.json"


def main() -> int:
    text = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            print("backend/openapi.json is out of date: run `python scripts/export_openapi.py` "
                  "and `npm run gen:api` in studycoach-frontend", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")  # LF on every OS, so the CI drift check is stable
    print(f"wrote {OUT.relative_to(BACKEND)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
