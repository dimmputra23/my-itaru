# ADR-0008: Peran RBAC tambahan

- Status: Diterima · 2026-12-04 · owner

## Keputusan
Selain 7 peran PRD §5, ditambah:

| Peran | Akses utama | Batasan |
|---|---|---|
| Validator SpPK | Validasi hasil lab, QC | Hanya hasil lab |
| Validator Sp.Rad | Validasi ekspertise radiologi | Hanya hasil radiologi |
| Kepala Unit | Persetujuan tukar shift & cuti unitnya | Hanya staf di unitnya |
| Petugas Gizi | Skrining gizi, diet order, distribusi makan | Tanpa resep |
| Fisioterapis / Rehab | Program & sesi rehab | Tanpa resep |
| Petugas CSSD | Siklus sterilisasi, distribusi set | Tanpa akses RME |
| Direksi / Manajemen | Dashboard eksekutif, Command Center (baca) | Tanpa PHI per pasien |

Semua peran tetap bisa disesuaikan lewat `user_permission_overrides`. Perlu tabel hierarki unit (gap §7).
