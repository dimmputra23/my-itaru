"""Ekspor kontrak OpenAPI publik core-api ke `contracts/` (ADR-0013: diakses lewat edge).

    python -m core_api.openapi_export PATH          # tulis
    python -m core_api.openapi_export --check PATH  # gagal bila berbeda (CI)

Hanya path `/api/` (yang diteruskan gateway). Respons 422 bawaan FastAPI diganti bentuk
error proyek `{"error": {"code", "message", "fields?"}}`.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from core_api.main import app

ERROR_REF = {"$ref": "#/components/schemas/ApiError"}
ERROR_SCHEMA = {
    "type": "object",
    "required": ["error"],
    "properties": {
        "error": {
            "type": "object",
            "required": ["code", "message"],
            "properties": {
                "code": {"type": "string"},
                "message": {"type": "string"},
                "fields": {"type": "array", "items": {"type": "string"}},
            },
        }
    },
}
ERROR_RESPONSE = {"description": "Error", "content": {"application/json": {"schema": ERROR_REF}}}


def build() -> dict[str, Any]:
    spec = app.openapi()
    spec["paths"] = {p: v for p, v in spec["paths"].items() if p.startswith("/api/")}
    for ops in spec["paths"].values():
        for op in ops.values():
            responses = op.setdefault("responses", {})
            responses.pop("422", None)
            responses["default"] = ERROR_RESPONSE
    schemas = spec.setdefault("components", {}).setdefault("schemas", {})
    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)
    schemas["ApiError"] = ERROR_SCHEMA
    spec["servers"] = [{"url": "/", "description": "security-edge (cookie sesi staf)"}]
    return spec


def render() -> str:
    return json.dumps(build(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m core_api.openapi_export")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("path", type=Path)
    args = ap.parse_args(argv)
    text = render()
    if args.check:
        current = args.path.read_text(encoding="utf-8") if args.path.exists() else ""
        if current != text:
            print(f"{args.path} usang; jalankan tanpa --check lalu commit.", file=sys.stderr)
            return 1
        return 0
    args.path.parent.mkdir(parents=True, exist_ok=True)
    args.path.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
