# ADR-0027: Multi-Branch — cabang, konfigurasi per cabang, transfer antar cabang (domain 14)

- Status: Diusulkan · 2026-12-07 · menunggu owner
- Terkait: PRD §7 domain 14, §4 modul 15 (Multi-Cabang), §5 RBAC (Super Admin), ADR-0012 (PHI), ADR-0013 (gateway Staff)

## Konteks

PRD §7 domain 14 menyebut `branches`, `branch_configs`, `cross_branch_transfers`. Seed `4ac394675d6b` sudah memberi `super_admin` izin `admin.branches.manage`. Semua cabang memakai satu basis data pusat (MPI tunggal); tabel klinis/operasional (kunjungan, stok, staf, poli) belum punya kolom cabang.

## Keputusan

1. **Tanpa izin baru.** Kelola cabang & konfigurasi = `admin.branches.manage`. Daftar cabang dibaca juga oleh `patient.register`, `patient.read`, `dashboard.executive.read`. Transfer: tulis `patient.register`; baca juga `patient.read`, `admin.branches.manage`.
2. **`branches`**: kode unik `^[A-Z0-9]{2,16}$`, jenis (`rumah_sakit`, `klinik`), status `active ↔ inactive` (tanpa hapus). Paling banyak satu cabang induk (indeks unik parsial `is_main`); memindah induk menurunkan induk lama di transaksi sama. Cabang induk tidak bisa dinonaktifkan (CHECK DB + 409).
3. **`branch_configs`**: kunci-nilai per cabang dengan daftar kunci tertutup (CHECK DB): `timezone` (divalidasi IANA), `kode_ppk_bpjs`, `satusehat_organization_id`, `jam_operasional`. **Bukan tempat kredensial** — secret integrasi tetap lewat env (aturan proyek).
4. **`cross_branch_transfers`**: pasien wajib (langsung atau dari kunjungan; harus cocok), cabang asal ≠ tujuan (CHECK DB), keduanya aktif. Status `requested → accepted → completed`, `requested → rejected`, `requested|accepted → cancelled`; tolak/batal wajib catatan (CHECK DB menjaga kelengkapan per status).
5. Zero-PHI: audit hanya id (+ nama field/kunci konfigurasi); alasan transfer, catatan keputusan, dan nilai konfigurasi tidak diaudit.

## Konsekuensi

- **Menyusul:** kolom `branch_id` di kunjungan/stok/staf/poli dan pelingkupan akses per cabang (staf hanya melihat data cabangnya), pemakaian `timezone` cabang menggantikan `FACILITY_TIMEZONE` global, pembuatan kunjungan otomatis di cabang tujuan saat transfer `completed`, dan dashboard lintas cabang (Command Center).
- Integrasi BPJS/SATUSEHAT per cabang tetap butuh kredensial env per cabang (503 bila kosong).
