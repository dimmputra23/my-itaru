# ADR-0038: Insiden keselamatan pasien — batas lapor 2×24 jam & RCA grading merah (B3)

- Status: Diusulkan · 2026-12-09 · menunggu owner
- Terkait: ADR-0028 (Patient Safety), PRD §7 domain 15, PMK 11/2017

## Konteks

ADR-0028 menunda batas waktu lapor 2×24 jam dan analisis akar masalah (RCA) untuk grading merah.

## Keputusan

1. **Batas lapor dihitung, tidak disimpan:** `IncidentView.report_deadline = occurred_at + 48 jam` dan `reported_late = reported_at > report_deadline` dihitung di SQL. Laporan terlambat tetap diterima (lebih baik terlambat daripada tidak dilapor) dan ditandai di UI; form lapor memberi peringatan sebelum kirim.
2. **RCA di baris insiden:** kolom `rca_root_cause`, `rca_action_plan`, `rca_by`, `rca_at`. CHECK `rca_complete`: semua kosong atau semua terisi. Kronologi tetap `description`.
3. **`PUT /api/v1/safety/incidents/{id}/rca`** (izin `safety.incident.manage`): hanya status `investigating` (409) dan grading `merah` (422); boleh diperbarui sampai ditutup. RCA yang sudah ada tetap tersimpan bila grading diturunkan.
4. **Tutup grading merah wajib RCA:** API 409 `INCIDENT_RCA_REQUIRED`; CHECK DB `red_needs_rca` ditambahkan `NOT VALID` agar insiden merah yang ditutup sebelum B3 tidak memblokir migrasi, baris baru/diubah tetap dicek.
5. Zero-PHI: aksi `incident.rca` diaudit tanpa isi RCA.

## Konsekuensi

- **Menyusul:** pelaporan ke KNKP, notifikasi otomatis saat mendekati batas lapor, form RCA terstruktur (tulang ikan/5 why) bila diminta owner.
