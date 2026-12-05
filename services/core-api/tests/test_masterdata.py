"""Importer master data (ADR-0010-c). Bagian DB butuh TEST_DATABASE_URL dan di-rollback."""

import io
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from core_api import masterdata
from core_api.masterdata import KINDS, ImportFailed, import_rows, parse_rows

DB_URL = os.environ.get("TEST_DATABASE_URL", "")
needs_db = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL tidak diisi")


def _parse(kind: str, csv_text: str) -> list[dict[str, object]]:
    return parse_rows(KINDS[kind], io.StringIO(csv_text))


def _errors(kind: str, csv_text: str) -> list[str]:
    with pytest.raises(ImportFailed) as exc:
        _parse(kind, csv_text)
    return exc.value.errors


# ---------- parsing (tanpa DB) ----------


def test_icd10_normalizes_and_validates() -> None:
    rows = _parse("icd10", "code,display\na00.0 ,  Uji   satu \nZ99,Uji dua\n")
    assert rows == [
        {"code": "A00.0", "display": "Uji satu"},
        {"code": "Z99", "display": "Uji dua"},
    ]
    errs = _errors("icd10", "code,display\nA0,x\nA00,\nA00,y\nA00,z\n")
    assert errs == [
        "baris 2: format kode salah",
        "baris 3: display kosong atau lebih dari 500 karakter",
        "baris 5: kode ganda",
    ]


def test_icd9cm_format() -> None:
    assert _parse("icd9cm", "code,display\n00.01,Uji\n")[0]["code"] == "00.01"
    assert _errors("icd9cm", "code,display\nA00,Uji\n") == ["baris 2: format kode salah"]


def test_region_level_and_parent_derived() -> None:
    rows = _parse("regions", "code,name\n35,Prov\n35.78,Kota\n35.78.01,Kec\n35.78.01.1001,Kel\n")
    assert [(r["level"], r["parent_code"]) for r in rows] == [
        (1, None),
        (2, "35"),
        (3, "35.78"),
        (4, "35.78.01"),
    ]
    assert _errors("regions", "code,name\n35.7,x\n") == ["baris 2: format kode wilayah salah"]


def test_clinic_optional_bpjs_code() -> None:
    rows = _parse("clinics", "code,name,bpjs_poli_code\nUMUM,Poli Umum,\nINT,Penyakit Dalam,int\n")
    assert rows[0]["bpjs_poli_code"] is None
    assert rows[1]["bpjs_poli_code"] == "INT"
    errs = _errors("clinics", "code,name,bpjs_poli_code\nGIGI,Gigi,a-b\n")
    assert errs == ["baris 2: format kode poli BPJS salah"]


def test_header_and_empty_file() -> None:
    assert _errors("icd10", "kode,nama\nA00,x\n") == [
        "header: kolom wajib tidak ada: code, display"
    ]
    assert _errors("icd10", "code,display\n") == ["file tidak berisi baris data"]
    assert _errors("clinics", "code,name,bpjs_poli_code\nUMUM\n") == [
        "baris 2: jumlah kolom kurang"
    ]


def test_cli_rejects_bad_file_before_touching_db(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:rahasia@127.0.0.1:1/db")
    f = tmp_path / "icd.csv"
    f.write_bytes("\ufeffcode,display\nSALAH,x\n".encode())
    code = masterdata.main(["import", "icd10", str(f), "--source-version", "uji"])
    err = capsys.readouterr().err
    assert code == 1
    assert "baris 2: format kode salah" in err
    assert "rahasia" not in err and "SALAH" not in err


def test_cli_requires_database_url(capsys: pytest.CaptureFixture[str]) -> None:
    assert masterdata.main(["import", "clinics", "x.csv"]) == 2
    assert "DATABASE_URL" in capsys.readouterr().err


# ---------- impor ke Postgres nyata ----------


@pytest.fixture
def conn() -> Iterator[Connection]:
    engine = create_engine(DB_URL)
    with engine.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()
    engine.dispose()


@needs_db
def test_import_upserts_and_deactivates_missing(conn: Connection) -> None:
    first = _parse("icd10", "code,display\nU01,Uji satu\nU02,Uji dua\n")
    assert import_rows(conn, "icd10", first, "v1") == {"rows": 2, "deactivated": 0}

    second = _parse("icd10", "code,display\nU01,Uji satu baru\n")
    assert import_rows(conn, "icd10", second, "v2") == {"rows": 1, "deactivated": 1}
    rows = dict(
        conn.execute(
            text("SELECT code, (display, is_active, source_version)::text FROM icd10_codes")
        ).all()
    )
    assert rows == {"U01": '("Uji satu baru",t,v2)', "U02": '("Uji dua",f,v1)'}

    audit = conn.execute(
        text(
            "SELECT details FROM audit_events WHERE action = 'masterdata.import' "
            "ORDER BY id DESC LIMIT 1"
        )
    ).scalar_one()
    assert audit == {"rows": 1, "deactivated": 1, "source_version": "v2"}


@needs_db
def test_icd_requires_source_version(conn: Connection) -> None:
    rows = _parse("icd9cm", "code,display\n00.01,Uji\n")
    with pytest.raises(ImportFailed):
        import_rows(conn, "icd9cm", rows, None)


@needs_db
def test_regions_need_parent_in_file_or_db(conn: Connection) -> None:
    orphan = _parse("regions", "code,name\n99.01,Kab Uji\n")
    with pytest.raises(ImportFailed) as exc:
        import_rows(conn, "regions", orphan, "v1")
    assert exc.value.errors == ["1 kode induk wilayah tidak ada di file maupun database"]

    # Urutan file bebas: anak sebelum induk tetap masuk.
    rows = _parse("regions", "code,name\n99.01.01,Kec Uji\n99.01,Kab Uji\n99,Prov Uji\n")
    assert import_rows(conn, "regions", rows, "v1")["rows"] == 3


@needs_db
def test_region_constraints_enforced_in_db(conn: Connection) -> None:
    conn.execute(
        text(
            "INSERT INTO regions (code, level, parent_code, name, source_version) "
            "VALUES ('98', 1, NULL, 'Prov', 'v1')"
        )
    )
    sp = conn.begin_nested()
    with pytest.raises(IntegrityError):
        conn.execute(
            text(
                "INSERT INTO regions (code, level, parent_code, name, source_version) "
                "VALUES ('98.01', 3, '98', 'Kab', 'v1')"
            )
        )
    sp.rollback()


@needs_db
def test_clinics_keep_id_on_reimport(conn: Connection) -> None:
    import_rows(conn, "clinics", _parse("clinics", "code,name,bpjs_poli_code\nUJI1,A,\n"), None)
    before = conn.execute(text("SELECT id FROM clinics WHERE code = 'UJI1'")).scalar_one()
    import_rows(conn, "clinics", _parse("clinics", "code,name,bpjs_poli_code\nUJI1,B,INT\n"), None)
    after = conn.execute(
        text("SELECT id, name, bpjs_poli_code FROM clinics WHERE code = 'UJI1'")
    ).one()
    assert (after.id, after.name, after.bpjs_poli_code) == (before, "B", "INT")
