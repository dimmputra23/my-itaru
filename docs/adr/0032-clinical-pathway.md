# ADR-0032: Clinical Pathway — templat, langkah, varians per kunjungan (domain 19)

- Status: Diusulkan · 2026-12-07 · menunggu owner
- Terkait: PRD §7 domain 19, §4 domain 3 (RME: *Clinical Pathway*), §5 RBAC, ADR-0014 (catatan klinis append-only)

## Konteks

PRD §7 domain 19 menyebut `pathway_templates`, `pathway_steps`, `pathway_variances`; §4 menaruh Clinical Pathway di RME. Seed `4ac394675d6b` belum punya izin pengelola templat.

## Keputusan

1. **Izin baru `pathway.template.manage`** (seed ke `kepala_unit`; komite medik lewat override). Pencatatan langkah memakai `rme.cppt.write` (dokter, perawat/bidan). Baca: `patient.read` atau salah satu izin di atas.
2. **Templat beku.** Templat dibuat sekaligus dengan langkahnya (kode unik `^[A-Z0-9_-]{1,32}$`, ICD-10 opsional & aktif, lama rawat 1–60 hari, hari langkah ≤ lama rawat). Isi tidak bisa diubah; revisi = templat baru, yang lama dinonaktifkan. Urutan langkah per hari dihitung server dari urutan input.
3. **Tanpa tabel penautan.** `pathway_variances` menyimpan hasil tiap langkah per kunjungan: `achieved` atau `variance` (jenis `pasien|klinisi|sistem` + alasan wajib; CHECK DB). Satu baris per (kunjungan, langkah). FK komposit `(step_id, template_id)` menjamin langkah milik templat yang dicatat.
4. **Satu templat per kunjungan**, ditetapkan oleh catatan pertama di bawah kunci baris kunjungan (`FOR UPDATE`); templat nonaktif ditolak untuk kunjungan baru tetapi tetap bisa diteruskan pada kunjungan yang sudah memakainya. Hanya kunjungan `arrived`/`in-progress`.
5. **Append-only** (trigger tolak UPDATE/DELETE/TRUNCATE); koreksi menyusul bila owner minta.
6. Audit `pathway.template.create|status`, `pathway.step.record`; details hanya jumlah langkah/flag/hasil/jenis varians. Alasan varians tidak diaudit.

## Konsekuensi

- UI `/pathway` (daftar & buat templat) dan tab RME "Clinical Pathway" (pilih templat, catat tercapai/varians).
- **Menyusul:** laporan rekap varians per templat, koreksi catatan lewat baris pengganti, saran templat dari diagnosis kunjungan.
