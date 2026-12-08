# ADR-0034: Multi-Branch — zona waktu per cabang + kunjungan otomatis saat transfer selesai

- Status: Diusulkan · 2026-12-08 · menunggu owner
- Terkait: PRD §7 domain 14, ADR-0027 (cabang), ADR-0033 (pelingkupan cabang), ADR-0017 (tanggal kerja SDM), ADR-0019 (hari cairan ICU)

## Konteks

ADR-0033 menyisakan dua hal: `FACILITY_TIMEZONE` global dipakai semua cabang walau cabang bisa berbeda zona (WIB/WITA/WIT), dan transfer `cross_branch_transfers` yang `completed` belum menghasilkan kunjungan di cabang tujuan.

## Keputusan

1. **Zona efektif** = `branch_configs.timezone` cabang terkait (sudah divalidasi IANA saat disimpan); cabang tanpa konfigurasi atau baris tanpa cabang memakai `FACILITY_TIMEZONE`. Helper `branch_scope.zone(conn, settings, branch_id)`.
2. **"Hari ini" staf** (`hr.staff_today`) memakai cabang tempat pegawai bertugas (`employees.branch_id`), juga untuk staf pusat yang lintas cabang. Berlaku di presensi, tukar jaga, STR/SIP kedaluwarsa, jadwal dokter, gizi, farmasi (terima stok, stok, kedaluwarsa, defekta, serah resep), portal (janji temu, check-in).
3. **Berbasis baris:** hari cairan ICU memakai zona cabang kunjungan.
4. **Tetap `FACILITY_TIMEZONE`:** rentang laporan lintas cabang (laporan narkotika bulanan, rekap CRM) sampai dashboard lintas cabang (B10).
5. **Transfer `complete`** membuat kunjungan `arrived` di cabang tujuan dalam transaksi yang sama, disimpan di kolom baru `cross_branch_transfers.destination_encounter_id` (nullable; transfer lama tetap valid):
   - Kelas: rawat inap (`IMP`) tetap `IMP`; selain itu `EMER` (diterima lewat IGD cabang tujuan; `AMB` butuh poli yang dipilih kemudian).
   - Penjamin mengikuti kunjungan asal; tanpa kunjungan asal `umum`. Poli/DPJP kosong.
   - Cabang tujuan harus aktif (409 `BRANCH_INACTIVE`); staf bercabang hanya boleh menyelesaikan transfer ke cabangnya (403 `BRANCH_FORBIDDEN`, ADR-0033).
   - Audit `encounter.create` hanya id (pasien, transfer); tanpa alasan transfer.

## Konsekuensi

- Kunjungan asal tidak ditutup otomatis; selesaikan di cabang asal seperti biasa.
- Penjamin BPJS di cabang tujuan tetap butuh SEP baru (di luar cakupan).
- Satu kueri tambahan per permintaan yang memakai "hari ini" staf.
