# ADR-0031: Disaster Recovery — jadwal backup, arsip, verifikasi restore (domain 18)

- Status: Diusulkan · 2026-12-07 · menunggu owner
- Terkait: PRD §7 domain 18, §4 domain 15 (backup terenkripsi), §5 RBAC (Super Admin / IT RS), ADR-0013 (identitas dari security-edge), ADR-0029 (keterangan hanya kode)

## Konteks

PRD §7 domain 18 menyebut `backup_schedules`, `backup_archives`, `restore_verification_logs`; §4 menuntut backup & pemulihan terenkripsi. Seed `4ac394675d6b` sudah punya `admin.backup.manage` (super_admin). Repo belum punya runner backup; core-api tidak boleh pura-pura sukses.

## Keputusan

1. **Izin tunggal `admin.backup.manage`** untuk baca & tulis semua endpoint `/api/v1/backup/*`. Tanpa izin baru.
2. **core-api hanya katalog/pencatat.** Job eksternal (pg_dump terenkripsi di host) melapor `POST /archives` (mulai, `running`) lalu `POST /archives/{id}/finish` (`completed`/`failed`) lewat identitas staf ADR-0013 sampai API key domain 17 ada. Tidak ada endpoint "jalankan backup".
3. **Jadwal**: kode unik, cakupan `database|files|full`, frekuensi `hourly|daily|weekly` dengan jam/hari wajib sesuai frekuensi (Pydantic + CHECK DB), masa simpan 1–3650 hari. **Target hanya kode** (`^[A-Z0-9_]{1,64}$`), bukan URL/kredensial; kredensial penyimpanan tetap di env host.
4. **Arsip** ditutup sekali (`running` → `completed`/`failed`, baris terkunci). `completed` wajib `is_encrypted`, ukuran >0, checksum SHA-256 hex (CHECK DB); `failed` wajib kode error. Terjadwal: target & `expires_at` dari jadwal aktif; manual wajib target, tanpa kedaluwarsa otomatis.
5. **Verifikasi restore** append-only, hanya arsip `completed`; lulus = checksum cocok tanpa kode error, gagal wajib kode error (CHECK DB).
6. **Terlambat** (`is_overdue`) dihitung server: jadwal aktif tanpa backup sukses dalam 2× interval (sejak dibuat bila belum pernah).
7. Semua tulis diaudit (`backup.schedule.create|update`, `backup.archive.start|finish`, `backup.restore.verify`); details hanya nama kolom/status. Tanpa PHI.

## Konsekuensi

- UI `/pemulihan` (tab Jadwal & Arsip; catat uji restore).
- **Menyusul:** runner/agen backup di host + enkripsi kunci di env, identitas mesin (domain 17), pemusnahan arsip kedaluwarsa, alert jadwal terlambat ke Command Center (B10).
