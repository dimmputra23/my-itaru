# core-api

- Python 3.12, FastAPI, SQLAlchemy 2, Alembic, psycopg 3. Paket di `src/core_api/`.
- Semua env lewat `config.Settings`; kredensial kosong → `*_configured` False → endpoint integrasi balas 503, tanpa mock.
- Model baru turunkan dari `db.Base`; migrasi `uv run alembic revision --autogenerate -m "..."`, review manual sebelum commit.
- Cek: `uv run pytest -q --tb=short -x`, `uv run ruff check --output-format concise .`, `uv run ruff format --check .`.
- Jalankan lewat `core-api` (access log mati). Bila memanggil uvicorn langsung wajib `--no-access-log`: query string bisa memuat istilah diagnosis.
- Gotcha: `opentelemetry-api<1.46` di-constraint (fastapi 0.165 tidak kompatibel dengan 1.46).
- Test constraint DB butuh `TEST_DATABASE_URL` (Postgres yang sudah `alembic upgrade head`); tanpa itu di-skip. CI menjalankannya.
- Master data (ADR-0010-c): ICD/wilayah/poli tidak di-commit. Isi lewat `python -m core_api.masterdata import ...`; jangan tambah CSV data ke repo atau seed poli bawaan.
- PHI (ADR-0012): NIK hanya lewat `core_api.phi.NikCipher`; simpan `nik_ciphertext` + `nik_blind_index`, cari via blind index. NIK, nama, No. RM, diagnosis tidak boleh di log/exception/audit details.
- Endpoint ber-auth pakai dependency `Staff` (ADR-0013) dan `staff.require_any(...)`; tulis `audit.record` di transaksi yang sama. Error lewat `ApiError`; jangan pakai `HTTPException(detail=...)` berisi input.
- Catatan klinis (ADR-0014): SOAP terkunci dan CPPT tidak bisa diubah/dihapus (trigger DB); koreksi lewat addendum. Jangan tulis migrasi/endpoint yang mengubah baris terkunci. Isi catatan dan kode diagnosis tidak masuk audit details.
- Dossier (ADR-0015): form baru/ubah = edit `dossier_forms.py` + naikkan `version` + test; jangan terima skor dari klien. Isi form dan skor tidak masuk audit details.
- SATUSEHAT (ADR-0016): jangan simpan payload FHIR/isi respons upstream; antrean hanya referensi, payload dibangun saat kirim. Uji upstream lewat `httpx.MockTransport`, bukan mock sukses di kode produksi.
- SDM (ADR-0017): lingkup Kepala Unit lewat `hr.require_unit_scope`; aksi diri lewat `hr.my_employee`. Tanggal kerja pakai `facility_today` (zona faskes), bukan `date.today()`. Alasan cuti, STR/SIP, kontak tidak masuk audit details.
- Farmasi (ADR-0018): saldo batch hanya diubah lewat `pharmacy.move_stock` (batch terkunci, kartu stok ditulis di transaksi sama); `stock_cards` append-only. Narkotika/psikotropika/LASA: penyerah ≠ penelaah. Signa, catatan telaah, alasan penyesuaian tidak masuk audit details.
- ICU (ADR-0019): flowsheet append-only; koreksi hanya lewat baris baru `supersedes_id`/`is_void`, tampilan pakai baris terkini. Rekap balance cairan per hari 07:00–07:00 zona faskes. Nilai klinis, bed, disposisi tidak masuk audit details.
- OK (ADR-0020): BMHP operasi hanya lewat `pharmacy.move_stock` dengan `surgery_consumable_id`; narkotika tetap via e-resep. `completed` wajib laporan + Surgical Safety Checklist final. Nama model Pydantic wajib unik lintas modul (FastAPI menimpa skema OpenAPI bernama sama; dijaga `test_openapi_export`).
- Gizi (ADR-0021): skrining append-only, risiko dihitung server (jangan terima dari klien); asesmen lengkap tetap di dossier `asesmen_gizi`. Ganti diet = order baru (order aktif dihentikan di transaksi sama). Jenis diet, skor, catatan, asupan tidak masuk audit details.
