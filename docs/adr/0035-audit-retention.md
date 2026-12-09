# ADR-0035: Masa simpan (retensi) audit trail

- Status: Diterima (mekanisme) · 2026-12-08 · **angka masa simpan menunggu keputusan owner**
- Induk: ADR-0010-a (audit hash-chain), pertanyaan terbuka #2

## Konteks
`audit_events` append-only dan berantai hash (ADR-0010-a). Tabel tumbuh terus; pada suatu saat baris lama harus bisa dipangkas tanpa merusak verifikasi rantai dan tanpa membuka jalan bagi runtime untuk menghapus audit.

Repo ini tidak memuat sumber regulasi atau keputusan owner tentang lama simpan audit (PRD tidak disalin; ADR-0010-a menunda). Angka tidak dikarang: masa simpan menjadi env `AUDIT_RETENTION_DAYS` **tanpa default**. Selama kosong, job menolak jalan (exit 2) dan tidak ada baris yang dihapus.

## Keputusan
1. **Segel per pangkas.** Tabel `audit_retention_seals` (append-only, trigger yang sama dengan audit) mencatat `cutoff`, `first_id..through_id`, `row_count`, `through_hash` (hash baris terakhir yang dipangkas), dan `archive_sha256`.
2. **Rantai tetap terverifikasi.** `audit_verify()` mengharapkan `prev_hash` baris pertama yang tersisa = `through_hash` segel terakhir (atau 32 byte nol bila belum pernah dipangkas). Trigger rantai melanjutkan dari segel terakhir bila tabel kosong. Signature `audit_verify()` tidak berubah (security-edge/SQLx tetap).
3. **Hanya prefiks.** Yang dipangkas selalu awal rantai: semua `id` sebelum baris pertama yang `occurred_at >= now() - AUDIT_RETENTION_DAYS`. Tidak ada penghapusan baris di tengah.
4. **DELETE dijaga DB.** `audit_events_block()` hanya meloloskan `DELETE` bila GUC lokal transaksi `myitaru.audit_purge = on` **dan** `id <= max(through_id)` segel. Runtime tetap tanpa hak `DELETE` (C2); job berjalan sebagai login anggota `myitaru_audit_owner` lewat `AUDIT_RETENTION_DATABASE_URL`, bukan `DATABASE_URL` runtime.
5. **Arsip sebelum hapus.** `--execute` wajib `--archive-dir`: baris dipangkas ditulis ke `audit-<first>-<through>.jsonl.gz` (mode 0600, fsync, rename atomik), SHA-256-nya masuk segel. Arsip berisi baris audit apa adanya (hanya ID/kode, tanpa PHI per ADR-0010-a) dan diperlakukan seperti backup: simpan terenkripsi bersama backup off-site (ADR-0031).
6. **Satu transaksi.** Kunci advisory rantai → verifikasi utuh → arsip → segel → hapus → verifikasi lagi. Gagal di mana pun = rollback; rantai rusak = tolak pangkas. Idempoten: jalan ulang tanpa baris lama = no-op.

```sh
# dry-run (default): hanya laporan id/cutoff
AUDIT_RETENTION_DAYS=<keputusan owner> AUDIT_RETENTION_DATABASE_URL=... \
  uv run python -m core_api.audit_retention
# eksekusi
... uv run python -m core_api.audit_retention --execute --archive-dir /srv/audit-archive
```

Output hanya jumlah, rentang `id`, dan waktu cutoff; pesan error driver dipotong ke nama kelas.

## Alternatif yang ditolak
- **Partisi bulanan + DROP PARTITION.** Butuh mengubah PK/urutan rantai dan tetap perlu segel; ditunda sampai volume nyata menuntut.
- **Checkpoint tanpa arsip.** Penghapusan tak bisa dibatalkan; arsip murah dan menjaga bukti.
- **Mematikan trigger saat pangkas.** Membuka jendela di mana DELETE apa pun lolos.

## Konsekuensi
- Owner wajib memutuskan `AUDIT_RETENTION_DAYS` (dengan acuan regulasi yang berlaku) sebelum job dijadwalkan; tanpa itu audit disimpan selamanya.
- Penjadwalan (cron/systemd timer) urusan ops, ikut runbook backup Fase 10.
- Downgrade migrasi ditolak bila sudah ada segel.
- DBA menjalankan ulang `infra/postgres/audit-role.sql` setelah migrasi ini (pemilik tabel segel, runtime hanya `SELECT`).
