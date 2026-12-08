# ADR-0033: Multi-Branch — `branch_id` di kunjungan/stok/staf/poli + pelingkupan akses

- Status: Diusulkan · 2026-12-08 · menunggu owner
- Terkait: PRD §7 domain 14, §4 modul 15 (Multi-Cabang), §5 RBAC, ADR-0027 (cabang), ADR-0017 (SDM), ADR-0018 (farmasi)

## Konteks

ADR-0027 menyisakan kolom cabang di tabel operasional dan pelingkupan "staf hanya melihat data cabangnya". Semua cabang berbagi satu basis data (MPI tunggal).

## Keputusan

1. **Kolom `branch_id`** (nullable, FK `branches` RESTRICT, berindeks) di `encounters`, `item_batches`, `employees`, `clinics`. **NULL = berlaku semua cabang** (data lama, faskes tunggal); tanpa backfill.
2. **Cabang staf = `employees.branch_id`** milik akun staf (pegawai aktif). Lintas cabang: izin pusat `admin.branches.manage` / `dashboard.executive.read`, atau staf tanpa cabang (faskes tunggal tetap berjalan tanpa konfigurasi). Tanpa izin baru. Helper: `core_api.branch_scope`.
3. **Baca:** staf bercabang hanya melihat baris cabangnya atau ber-NULL. Baris cabang lain dibalas 404 (keberadaan tidak bocor). Berlaku di kunjungan (detail, ubah status, riwayat per pasien), stok (daftar, kedaluwarsa, kartu stok, penyesuaian, transfer), FEFO serah resep & BMHP OK, direktori/detail/ubah pegawai, daftar poli.
4. **Tulis:** `branch_id` diminta harus cabang aktif; staf bercabang hanya boleh cabangnya (403 `BRANCH_FORBIDDEN`), bila kosong memakai cabangnya. Kunjungan: poli bercabang menetapkan cabang bila kosong dan wajib cocok (422 `CLINIC_BRANCH_MISMATCH`). Transfer stok antar lokasi mewarisi cabang batch asal (mutasi stok antar cabang di luar cakupan).
5. **Identitas batch** = item + cabang + lokasi + batch + kedaluwarsa (indeks unik `NULLS NOT DISTINCT`, PostgreSQL ≥15).
6. **Poli:** impor CSV `clinics` menerima kolom opsional `branch_code` (kode cabang aktif; kosong = semua cabang).

## Konsekuensi

- Modul turunan kunjungan (RME, OK, ICU, gizi, rehab, telemedicine, portal) belum menyaring per cabang di tingkat daftar mereka sendiri; akses tetap melalui id kunjungan. Menyusul bila owner meminta.
- Laporan stok minimum/defecta dan laporan narkotika belum dipecah per cabang.
- Menyusul (B6): `timezone` cabang menggantikan `FACILITY_TIMEZONE`, kunjungan otomatis di cabang tujuan saat transfer `completed`; (B10) dashboard lintas cabang.
- Downgrade gagal bila sudah ada batch identik di dua cabang (gabungkan manual dulu).
