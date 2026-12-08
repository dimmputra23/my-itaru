# ADR-0010-a: Tabel audit trail (hash-chain)

- Status: Diterima · 2026-12-05 · owner (masa simpan ditunda)
- Induk: ADR-0010 (kelompok "Audit trail")

## Konteks
PRD §2, §5, dan Core-15 mewajibkan *Audit Trail* yang tidak dapat diubah untuk setiap aktivitas pengguna, dicatat oleh layanan Rust. PRD §7 tidak punya tabel untuknya. Repo lama punya empat sistem audit terpisah dan semuanya bisa diubah (gap analysis §5).

Ada ketegangan dengan Zero-PHI logging (gap analysis, inkonsistensi #19): audit pasti merujuk pasien. Penyelesaiannya, audit disimpan di Postgres, bukan di stdout/log, dan hanya memuat ID, bukan isi PHI.

## Keputusan

### Tabel `audit_events`
| Kolom | Tipe | Catatan |
|---|---|---|
| `id` | `bigint` identity | Urutan rantai |
| `occurred_at` | `timestamptz` | Default `now()` |
| `actor_kind` | `text` | `staff` / `patient` / `system` |
| `actor_user_id` | `uuid` null | FK `staff_users`; null untuk `system` dan `patient` |
| `session_id` | `uuid` null | Sesi yang melakukan aksi |
| `action` | `text` | Kunci bertitik, mis. `auth.login.success`, `rme.soap.validate` |
| `resource_type` | `text` null | Mis. `encounter` |
| `resource_id` | `text` null | ID internal, bukan No RM/NIK |
| `outcome` | `text` | `success` / `denied` / `error` |
| `ip` | `inet` null | |
| `details` | `jsonb` | Hanya ID dan kode; tanpa nama, NIK, No RM, diagnosis, isi catatan |
| `prev_hash` | `bytea` 32 byte | Hash baris sebelumnya; baris pertama 32 byte nol |
| `hash` | `bytea` 32 byte, unik | `SHA-256(prev_hash ‖ JSON kanonik kolom lain)` |

### Anti-manipulasi
1. **Append-only di database.** Trigger menolak `UPDATE`, `DELETE`, dan `TRUNCATE`. Role aplikasi hanya diberi `INSERT` dan `SELECT`.
2. **Satu penulis.** Hanya security-edge yang menulis. Setiap insert mengambil `pg_advisory_xact_lock` agar rantai tetap linear.
3. **Verifier.** Perintah/endpoint yang menghitung ulang rantai dan melaporkan `id` pertama yang rusak. Syarat keluar Fase 1: manipulasi terdeteksi oleh test.
4. **Jangkar di luar DB.** Hash baris terakhir disalin berkala ke luar database, supaya penulisan ulang seluruh rantai oleh pemegang akses DB tetap ketahuan. Disimpan di backup off-site terenkripsi (diputuskan owner 2026-12-05), ikut jadwal backup Fase 10; sampai backup itu ada, jangkar ditulis ke file terpisah yang ikut di-backup manual.

### Akses
Membaca audit butuh izin `audit.read`, bawaan hanya Super Admin / IT RS (PRD §5). Tidak ada izin untuk mengubah atau menghapus.

### Role produksi
`infra/postgres/audit-role.sql` menyiapkan `myitaru_audit_owner` (NOLOGIN) dan `myitaru_audit_writer` (NOLOGIN). Owner memegang tabel, sequence, dan fungsi; role `myitaru_audit_writer` hanya mendapat `SELECT`, `INSERT`, `USAGE` sequence yang diperlukan trigger, dan `EXECUTE` verifier read-only. DBA memberi role ini ke login runtime layanan yang tetap memiliki grant aplikasi non-audit. Script mencabut grant audit langsung runtime dan PUBLIC, lalu memeriksa tidak ada hak audit `UPDATE`, `DELETE`, atau `TRUNCATE`.

Jalankan setelah `alembic upgrade head` sebagai DBA, dengan nama role migrasi dan runtime yang berbeda:

```sh
psql "$DATABASE_ADMIN_URL" -v ON_ERROR_STOP=1 \
  -v migration_role="$ALEMBIC_DB_ROLE" \
  -v runtime_role="$SECURITY_EDGE_DB_ROLE" \
  -f infra/postgres/audit-role.sql
```

Login runtime harus terpisah dari role migrasi, pemilik objek, dan superuser. Jika login runtime mewarisi grant audit yang lebih luas dari role lain, script menolak konfigurasi. Kredensial admin hanya diberikan lewat environment; script tidak membuat password atau mengubah DB secara otomatis.

## Alternatif yang ditolak
- **HMAC per baris dengan secret.** Bila secret bocor, seluruh riwayat bisa dipalsukan ulang.
- **File log.** Bertentangan dengan Zero-PHI logging dan mudah diubah.
- **Ledger/blockchain eksternal.** Terlalu berat untuk tim dua orang; jangkar berkala sudah cukup.

## Konsekuensi
- Insert audit diserialkan; perlu diukur saat beban nyata. Bila lambat, pecah rantai per hari dengan jangkar per rantai.
- Tabel tumbuh terus; partisi per bulan bisa ditambah nanti tanpa mengubah rantai.
- Migrasi ditulis di core-api (ADR-0002), penulisannya di security-edge (Fase 1d).

## Pertanyaan terbuka untuk owner
1. ~~Tujuan jangkar~~ — diputuskan: backup off-site terenkripsi.
2. Masa simpan audit — mekanisme di ADR-0034 (segel + arsip + pangkas prefiks); angka `AUDIT_RETENTION_DAYS` masih ditunda owner. Selama kosong, tidak ada baris yang dihapus.
