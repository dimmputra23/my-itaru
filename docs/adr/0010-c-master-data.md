# ADR-0010-c: Master ICD-10, ICD-9-CM, wilayah, dan poli

- Status: Diterima · 2026-12-05 · owner
- Induk: ADR-0010 (kelompok "Master ICD-10/ICD-9-CM, wilayah" dan "Antrean/poli/penjamin")

## Konteks
PRD §7 punya `diagnoses_icd10` dan `procedures_icd9` (diagnosis/tindakan per kunjungan), tapi tidak punya tabel master kodenya. Dokter wajib memilih kode ICD-10/ICD-9 (PRD §3 alur 2, §5). Pendaftaran butuh alamat terstruktur (wilayah) dan pilihan poli (PUB-03, PAT-02, modul 1–2).

Kendala data:
- **ICD-10** milik WHO; redistribusi butuh lisensi. Kemenkes memakai ICD-10 versi 2010 untuk INA-CBG dan SATUSEHAT.
- **ICD-9-CM** volume 3 (prosedur) dari CMS AS berstatus domain publik; versi yang dipakai INA-CBG adalah ICD-9-CM 2010.
- **Wilayah** mengikuti kode Kemendagri (provinsi, kab/kota, kecamatan, desa/kelurahan), sekitar 90 ribu baris. Data pemerintah, tapi kode berubah lewat keputusan menteri baru.
- **Poli** berbeda per faskes; tidak ada daftar baku untuk di-seed.

## Keputusan

### Tabel (core-api, Alembic)
| Tabel | Kolom utama | Catatan |
|---|---|---|
| `icd10_codes` | `code` PK, `display`, `is_active`, `source_version` | Kode dinonaktifkan, tidak dihapus, agar diagnosis lama tetap terbaca |
| `icd9cm_codes` | `code` PK, `display`, `is_active`, `source_version` | Sama |
| `regions` | `code` PK (mis. `35.78.01.1001`), `level` 1–4, `parent_code` FK, `name`, `is_active`, `source_version` | Format kode divalidasi per level |
| `clinics` | `id` uuid, `code` unik, `name`, `bpjs_poli_code` null, `is_active` | Diisi admin per faskes |

Semua tabel non-PHI.

### Data tidak di-commit ke repo
Repo hanya memuat skema dan importer. Data diambil owner dari sumber resmi lalu diimpor:

```
uv run python -m core_api.masterdata import icd10 <file.csv> --source-version "ICD-10 2010"
uv run python -m core_api.masterdata import icd9cm <file.csv> --source-version "ICD-9-CM 2010"
uv run python -m core_api.masterdata import regions <file.csv> --source-version "Kepmendagri <nomor>"
uv run python -m core_api.masterdata import clinics <file.csv>
```

Importer:
- Memvalidasi setiap baris (format kode, panjang, induk wilayah ada) dan membatalkan seluruh impor bila ada satu baris salah. Pesan error menyebut nomor baris, bukan isi.
- Idempoten (upsert). Kode yang tidak ada lagi di file baru dinonaktifkan, tidak dihapus.
- Mencatat `masterdata.import` ke audit trail (jenis, jumlah baris, versi sumber).

Tanpa data, fitur pemilihan kode membalas daftar kosong. Tidak ada data contoh palsu.

## Alternatif yang ditolak
- **Commit CSV ICD-10 ke repo.** Melanggar lisensi WHO bila repo dibagikan.
- **Ambil dari API SATUSEHAT saat runtime.** Butuh kredensial dan koneksi; pencarian kode dokter harus tetap jalan offline.
- **Seed daftar poli umum.** Nama dan kode poli tiap faskes berbeda; seed akan salah di sebagian besar instalasi.

## Konsekuensi
- Instalasi baru belum bisa input diagnosis sampai owner mengimpor ICD.
- Pembaruan kode wilayah cukup impor ulang dengan versi sumber baru.
- Pemetaan kode poli ke BPJS (`bpjs_poli_code`) diisi manual oleh admin.

## Keputusan owner (2026-12-05)
1. Data master tidak di-commit; diimpor lewat CSV dari sumber resmi.
2. Poli mulai kosong: impor CSV sekarang, layar admin menyusul. Tanpa daftar bawaan.
3. Kolom CSV (UTF-8, baris header wajib): ICD `code,display`; wilayah `code,name` (level dan induk diturunkan dari kode); poli `code,name,bpjs_poli_code` (kolom terakhir boleh kosong).
