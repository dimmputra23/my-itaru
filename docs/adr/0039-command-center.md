# ADR-0039: Command Center lintas cabang (B10)

- Status: Diusulkan · 2026-12-09 · menunggu owner
- Terkait: ADR-0027 (Multi-Branch), ADR-0029 (Monitoring), ADR-0033 (pelingkupan cabang), ADR-0034 (zona waktu cabang), ADR-0008 (RBAC direksi)

## Konteks

ADR-0027 dan ADR-0029 menunda "dashboard lintas cabang (Command Center)". Data per cabang sudah ada sejak ADR-0033 (`branch_id` di kunjungan, batch stok) dan transfer antarcabang (ADR-0027). Direksi (ADR-0008) membaca Command Center tanpa PHI per pasien.

## Keputusan

1. **Tanpa tabel, migrasi, atau izin baru.** `GET /api/v1/command-center/overview` menghitung agregat langsung dari tabel operasional. Baca = `command_center.read`, `dashboard.executive.read`, atau `admin.branches.manage`.
2. **Hanya hitungan per cabang aktif**: kunjungan hari ini (total, AMB, EMER, IMP; tanpa `planned`/`cancelled`), kunjungan aktif (`arrived`/`in-progress`), rawat inap aktif, transfer `requested`/`accepted` masuk & keluar, batch stok ber-saldo dengan ED ≤ 30 hari. Tidak ada id/nama pasien, diagnosis, atau nama staf.
3. **"Hari ini" per zona cabang** (`branch_configs.timezone`, fallback `FACILITY_TIMEZONE`), dihitung di SQL.
4. **Pelingkupan ADR-0033**: staf bercabang tanpa izin pusat hanya melihat cabangnya. Data `branch_id` NULL dilaporkan sebagai baris "Tanpa cabang" agar tidak salah dibebankan ke satu cabang. Total = jumlah baris yang tampil.
5. **Tidak diaudit** (baca agregat tanpa PHI), sama seperti ringkasan monitoring.

## Konsekuensi

- UI `/command-center` (web-core) untuk direksi & admin cabang: kartu total + tabel per cabang.
- Topologi satu core per cabang (gap analysis §7.5) belum diputuskan owner; bila dipilih, agregat dikirim lewat outbox antarcabang dan endpoint ini menjadi pembaca tabel agregat tersebut.
- **Menyusul:** tren historis/grafik, ambang alert, metrik keuangan/klaim (butuh domain billing), status monitoring per cabang.
