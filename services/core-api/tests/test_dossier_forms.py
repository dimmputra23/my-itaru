"""Definisi, validasi, dan skor form dossier (ADR-0007, ADR-0015). Tanpa DB."""

import importlib.util
from decimal import Decimal
from pathlib import Path

import pytest

from core_api.dossier_forms import FORMS, DossierError, compute, missing_required, validate

SEED = next(Path(__file__).parents[1].glob("migrations/versions/4ac394675d6b_*.py"))


def _seeded_permissions() -> set[str]:
    spec = importlib.util.spec_from_file_location("seed", SEED)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {p for _, perms in mod.ROLES.values() for p in perms}


def test_catalog_integrity() -> None:
    assert len(FORMS) == 24  # 25 form ADR-0007 minus CPPT (tabel sendiri)
    assert "cppt" not in FORMS
    seeded = _seeded_permissions()
    for form in FORMS.values():
        assert form.write and set(form.write) <= seeded, form.code
        assert len(form.by_code) == len(form.fields), form.code
        for f in form.fields:
            if f.type in ("choice", "multichoice"):
                codes = [o.code for o in f.options]
                assert codes and len(codes) == len(set(codes)), f.code
        if form.score is None:
            continue
        mins = [b.min for b in form.score.bands]
        assert mins == sorted(mins), form.code
        cases = dict(form.score.cases).values() if form.score.switch else [form.score.terms]
        for terms in cases:
            for t in terms:
                f = form.by_code[t.field]
                if t.column:
                    assert t.column in {c.code for c in f.columns}
                elif f.type == "choice":
                    assert all(o.points is not None for o in f.options), f.code


def _score(code: str, data: dict) -> tuple[Decimal | None, str | None]:
    form = FORMS[code]
    return compute(form, validate(form, data))


MORSE_MAX = {
    "riwayat_jatuh": "ya",
    "diagnosis_sekunder": "ya",
    "alat_bantu": "furnitur",
    "terapi_iv": "ya",
    "gaya_berjalan": "terganggu",
    "status_mental": "lupa",
}


@pytest.mark.parametrize(
    ("code", "data", "expected"),
    [
        ("risiko_jatuh_morse", MORSE_MAX, (Decimal(125), "tinggi")),
        (
            "risiko_jatuh_morse",
            {
                **{k: "tidak" for k in ("riwayat_jatuh", "diagnosis_sekunder", "terapi_iv")},
                "alat_bantu": "kruk",
                "gaya_berjalan": "lemah",
                "status_mental": "sadar",
            },
            (Decimal(25), "sedang"),
        ),  # fmt: skip
        (
            "risiko_jatuh_humpty_dumpty",
            {
                "usia": "ge13",
                "jenis_kelamin": "perempuan",
                "diagnosis": "lain",
                "kognitif": "baik",
                "lingkungan": "rawat_jalan",
                "sedasi": "gt48",
                "obat": "lain",
            },
            (Decimal(7), "rendah"),
        ),  # fmt: skip
        (
            "risiko_jatuh_humpty_dumpty",
            {
                "usia": "lt3",
                "jenis_kelamin": "laki",
                "diagnosis": "lain",
                "kognitif": "baik",
                "lingkungan": "rawat_jalan",
                "sedasi": "gt48",
                "obat": "lain",
            },
            (Decimal(11), "rendah"),
        ),  # fmt: skip
        (
            "apgar_neonatal",
            {
                "menit": "1",
                "appearance": "1",
                "pulse": "2",
                "grimace": "1",
                "activity": "1",
                "respiration": "1",
            },
            (Decimal(6), "sedang"),
        ),  # fmt: skip
        ("manajemen_nyeri", {"skala": "nrs", "skor_nrs": 4}, (Decimal(4), "sedang")),
        ("manajemen_nyeri", {"skala": "wong_baker", "skor_wong_baker": "8"}, (Decimal(8), "berat")),
        (
            "manajemen_nyeri",
            {
                "skala": "flacc",
                **{
                    f"flacc_{k}": "0"
                    for k in ("wajah", "kaki", "aktivitas", "menangis", "kenyamanan")
                },
                "flacc_kaki": "1",
            },
            (Decimal(1), "ringan"),
        ),  # fmt: skip
        (
            "fluid_balance",
            {
                "periode_mulai": "2026-12-06T07:00:00+07:00",
                "periode_selesai": "2026-12-06T14:00:00+07:00",
                "intake": [
                    {"waktu": "08:00", "sumber": "infus", "volume_ml": 1000},
                    {"waktu": "12:00", "sumber": "oral", "volume_ml": 500},
                ],
                "output": [{"waktu": "10:00", "sumber": "urin", "volume_ml": 900}],
                "iwl_ml": 300,
            },
            (Decimal(300), None),
        ),  # fmt: skip
    ],
)
def test_scores(code: str, data: dict, expected: tuple) -> None:
    assert _score(code, data) == expected


def test_barthel_bounds() -> None:
    form = FORMS["barthel_index"]
    best = {f.code: f.options[-1].code for f in form.fields}
    worst = {f.code: f.options[0].code for f in form.fields}
    assert _score("barthel_index", best) == (Decimal(100), "mandiri")
    assert _score("barthel_index", worst) == (Decimal(0), "total")


def test_partial_has_no_score_and_reports_missing() -> None:
    form = FORMS["risiko_jatuh_morse"]
    data = validate(form, {"riwayat_jatuh": "ya"})
    assert compute(form, data) == (None, None)
    assert "status_mental" in missing_required(form, data)
    pain = FORMS["manajemen_nyeri"]
    assert missing_required(pain, {}) == ["skala"]
    assert missing_required(pain, {"skala": "flacc"})[0] == "flacc_wajah"
    fluid = FORMS["fluid_balance"]
    assert compute(fluid, {"periode_mulai": "x"}) == (Decimal(0), None)  # baris kosong = 0


@pytest.mark.parametrize(
    ("data", "field", "reason"),
    [
        ({"Budi Santoso": "x"}, "data", "unknown_field"),
        ({"riwayat_jatuh": "mungkin"}, "riwayat_jatuh", "option"),
        ({"intervensi": 5}, "intervensi", "type"),
        ({"intervensi": "x" * 20_001}, "intervensi", "too_long"),
    ],
)
def test_validation_errors_name_field_not_value(data: dict, field: str, reason: str) -> None:
    with pytest.raises(DossierError) as e:
        validate(FORMS["risiko_jatuh_morse"], data)
    assert (e.value.field, e.value.reason) == (field, reason)
    assert "Budi" not in str(e.value)


@pytest.mark.parametrize(
    ("code", "data", "field", "reason"),
    [
        ("asesmen_awal_ranap", {"suhu": 50}, "suhu", "range"),
        ("asesmen_awal_ranap", {"nadi": 80.5}, "nadi", "type"),
        ("asesmen_awal_ranap", {"nadi": True}, "nadi", "type"),
        ("general_consent", {"waktu_tanda_tangan": "2026-12-06T08:00:00"}, "waktu_tanda_tangan",
         "timezone"),
        ("general_consent", {"waktu_tanda_tangan": "kemarin"}, "waktu_tanda_tangan", "format"),
        ("general_consent", {"persetujuan_perawatan": "ya"}, "persetujuan_perawatan", "type"),
        ("fluid_balance", {"intake": [{"waktu": "08:00", "sumber": "oral"}]},
         "intake[0].volume_ml", "required"),
        ("fluid_balance", {"intake": [{"waktu": "08:00", "x": 1}]}, "intake[0]", "unknown_field"),
        ("fluid_balance", {"intake": [{"waktu": "08:00", "sumber": "oral", "volume_ml": 1}] * 201},
         "intake", "too_many_rows"),
    ],
)  # fmt: skip
def test_type_checks(code: str, data: dict, field: str, reason: str) -> None:
    with pytest.raises(DossierError) as e:
        validate(FORMS[code], data)
    assert (e.value.field, e.value.reason) == (field, reason)


def test_normalization() -> None:
    form = FORMS["general_consent"]
    out = validate(
        form,
        {"privasi_permintaan": "  ", "saksi_nama": " Ani ", "nilai_kepercayaan": None},
    )
    assert out == {"saksi_nama": "Ani"}
