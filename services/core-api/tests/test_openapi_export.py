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


def test_model_names_unique_across_modules() -> None:
    """FastAPI menimpa skema OpenAPI bernama sama tanpa peringatan; nama model wajib unik."""
    import collections
    import inspect
    import sys

    import pydantic

    import core_api.main  # noqa: F401

    seen: dict[str, set[str]] = collections.defaultdict(set)
    for name, mod in list(sys.modules.items()):
        if not name.startswith("core_api."):
            continue
        for cls_name, obj in vars(mod).items():
            if (
                inspect.isclass(obj)
                and issubclass(obj, pydantic.BaseModel)
                and obj.__module__ == name
            ):
                seen[cls_name].add(name)
    # `Decision` di hr_duty/hr_attendance identik ({approve: bool}), jadi aman.
    clashes = {k: v for k, v in seen.items() if len(v) > 1 and k != "Decision"}
    assert clashes == {}
