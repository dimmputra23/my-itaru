# ADR-0020: Kamar Operasi (OK) — paket, booking, BMHP operasi, laporan operasi (domain 07)

- Status: Diusulkan · 2026-12-06 · menunggu owner
- Terkait: PRD §4.4 butir 8, §5 (Dokter: Order OK), §7 domain 07, ADR-0015 (form `laporan_operasi`, `surgical_safety_checklist`), ADR-0018 (stok batch FEFO, kartu stok)

## Konteks

PRD §7 domain 07 menyebut `surgery_bookings`, `surgery_packages`, `surgery_consumables`, `surgery_reports`. §4.4 butir 8 meminta booking kamar operasi, paket tindakan, pencatatan obat/BMHP operasi, status intra-operasi, dan laporan operasi. Narasi laporan operasi dan Surgical Safety Checklist WHO sudah ada sebagai form dossier (ADR-0015), jadi tidak diduplikasi.

## Keputusan

1. **`surgery_packages`** (izin baru `ok.package.manage`, Kepala Unit): kode unik, nama, kode ICD-9-CM opsional (harus aktif), estimasi durasi, dan daftar BMHP bawaan sebagai JSONB `[{item_id, quantity}]` (maks 50, item aktif non-narkotika divalidasi saat simpan; tanpa tabel tambahan). Hanya acuan isian, bukan tarif.
2. **`surgery_bookings`**: per kunjungan aktif (kelas apa pun, termasuk ODS rawat jalan). Kamar = kode teks `^[a-z0-9_]{1,32}$`. Operator dan dokter anestesi = akun staf aktif. Jenis anestesi (`umum`, `regional`, `lokal`, `sedasi`), urgensi (`elektif`, `cito`). Dibuat oleh dokter (`order.ok.create`) atau petugas OK (izin baru `ok.schedule.manage`, Perawat/Bidan). **Bentrok jadwal** kamar yang sama (booking belum selesai/batal, rentang waktu beririsan) → 409; dicek di bawah advisory lock per kamar (tanpa ekstensi `btree_gist`).
3. **Status intra-operasi**: `scheduled` → `pre_op` (pasien tiba) → `in_surgery` (insisi) → `recovery` (selesai operasi, ruang pulih) → `completed`. `scheduled`/`pre_op` → `cancelled` dengan alasan. Tiap status mencatat waktunya. Penggeser status: `ok.schedule.manage` atau operator booking. Jadwal ulang hanya saat `scheduled`.
4. **Syarat `completed`**: ada `surgery_reports` untuk booking itu **dan** form `surgical_safety_checklist` final di kunjungan yang sama, difinalkan setelah pasien tiba (`pre_op`).
5. **`surgery_consumables`** (`ok.schedule.manage`): pemakaian obat/BMHP dari depo (mis. `depo_ok`) dengan FEFO, satu baris per batch, saat `pre_op`/`in_surgery`/`recovery`. Pengembalian = baris `return` yang merujuk baris pemakaian, maksimal sisa yang belum dikembalikan, stok kembali ke batch yang sama. Append-only (trigger). Kartu stok mendapat jenis mutasi `surgery_use`/`surgery_return` dengan rujukan `surgery_consumable_id` wajib. **Narkotika/psikotropika ditolak** (409): tetap lewat e-resep dan verifikasi ganda farmasi (ADR-0018).
6. **`surgery_reports`** (operator booking, `order.ok.create`): satu per booking, tidak bisa diubah/dihapus (trigger). Data terstruktur: kode ICD-9-CM tindakan utama, kelas luka (`bersih`, `bersih_terkontaminasi`, `terkontaminasi`, `kotor`), perdarahan mL, spesimen PA, komplikasi. Narasi wajib merujuk dossier `laporan_operasi` final di kunjungan yang sama. Koreksi lewat addendum dossier (ADR-0014).
7. **Zero-PHI**: audit hanya id, status, dan jumlah. Nama tindakan, komplikasi, alasan batal, dan kode tindakan tidak masuk audit details atau log.

## Konsekuensi

- Pemakaian BMHP operasi langsung tercermin di kartu stok dan bisa direkonstruksi.
- Tarif/billing paket operasi menyusul di domain keuangan. Jadwal operasi untuk pasien (PAT-05) menyusul di portal pasien.
