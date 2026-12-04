# ADR-0010: Tabel tambahan di luar 19 domain PRD §7

- Status: Diterima · 2026-12-04 · owner

## Keputusan
Tabel boleh ditambah hanya bila dibutuhkan fitur yang sudah ada di PRD §4. Setiap kelompok tabel dicatat di ADR turunan (0010-a, 0010-b, ...) sebelum migrasi Alembic ditulis.

## Kelompok yang sudah teridentifikasi (gap analysis §4.5–4.6)
Laboratorium & Bank Darah · Radiologi · Billing/Master Tarif/Kwitansi/Shift Kasir · BPJS (SEP, rujukan, surat kontrol, PRB, klaim, log VClaim) · Manajemen berkas RM (KLPCM, pelepasan, peminjaman, retensi) · Antrean/poli/penjamin · Bangsal/bed/admisi/mutasi/triase IGD/askep · Audit trail · Notifikasi & OTP · Keluarga/tanggungan · Registry dokumen QR · Dokumen SOP · Master ICD-10/ICD-9-CM, wilayah, tanda vital, problem list, imunisasi, tumbuh kembang · Lampiran file · Hierarki unit · Identitas & templat WA.

Nama tabel antrean SATUSEHAT: `fhir_sync_queue` (§7) dipakai; `satusehat_outbox` (§6) dianggap alias.
