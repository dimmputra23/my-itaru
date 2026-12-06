"""Kontrak publik core-api: hanya /api/, error bentuk proyek, file di repo mutakhir."""

from pathlib import Path

from core_api.openapi_export import build, main

CONTRACT = Path(__file__).parents[3] / "contracts" / "openapi" / "core-api.json"


def test_only_api_paths_and_project_errors() -> None:
    spec = build()
    assert spec["paths"] and all(p.startswith("/api/") for p in spec["paths"])
    schemas = spec["components"]["schemas"]
    assert "HTTPValidationError" not in schemas and "ApiError" in schemas
    for ops in spec["paths"].values():
        for op in ops.values():
            assert "422" not in op["responses"] and "default" in op["responses"]


def test_committed_contract_is_current() -> None:
    assert main(["--check", str(CONTRACT)]) == 0
