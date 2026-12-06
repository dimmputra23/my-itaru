# ADR-0018: Farmasi & Inventori — katalog, stok batch, e-resep, defecta (domain 05)

- Status: Diusulkan · 2026-12-06 · menunggu owner
- Terkait: PRD §4.4 butir 10, §5 (Dokter: *Clinical Safety Check*; Apoteker: verifikasi ganda Narkotika/LASA), §7 domain 05 dan 15, ADR-0010 (master data tidak di-commit), ADR-0017 (unit = kode teks)

## Konteks

PRD §7 domain 05 menyebut `items_catalog`, `item_batches`, `stock_cards`, `prescriptions`, `prescription_items`, `defecta_orders`. §4.4 butir 10 meminta e-resep Apotek Ralan/Ranap, etiket otomatis, referensi Fornas/KFA, pelaporan Narkotika/Psikotropika/LASA, stok multi-gudang/depo berbasis batch + kedaluwarsa (FEFO), dan perencanaan pengadaan (Defecta). Izin `rx.write` (dokter) dan `pharmacy.*` (apoteker) sudah ada sejak seed peran.

## Keputusan

1. **`items_catalog`**: kode unik, nama, nama generik, sediaan, kekuatan, satuan terkecil, jenis (`obat`, `bmhp`, `alkes`), kode KFA opsional, penanda Fornas, golongan (`none`, `narkotika`, `psikotropika`), penanda LASA dan *high alert*, stok minimum dan maksimum, status aktif. Isi katalog (Fornas/KFA) adalah master data: diisi admin farmasi lewat API, **tidak di-commit**. Data referensi Kemenkes tidak dibundel.
2. **Lokasi stok = kode teks** `^[a-z0-9_]{1,64}$` (mis. `gudang_utama`, `depo_ralan`, `depo_ranap`), sama dengan pola unit ADR-0017. Tabel lokasi menyusul bila dibutuhkan.
3. **`item_batches`**: satu baris per item + lokasi + nomor batch + tanggal kedaluwarsa (unik), jumlah di tangan bilangan bulat satuan terkecil, tidak boleh negatif.
4. **`stock_cards`**: buku besar mutasi **append-only** (trigger menolak UPDATE/DELETE/TRUNCATE). Jenis: `receive`, `dispense`, `transfer_out`, `transfer_in`, `adjust`. Tiap baris mencatat delta, saldo batch setelahnya, pelaku, dan verifikator (wajib berbeda dari pelaku bila diisi). Saldo batch dan kartu stok diubah dalam transaksi yang sama dengan baris batch dikunci.
5. **E-resep**: `prescriptions` per kunjungan aktif. Ralan untuk kunjungan `AMB`/`EMER`, Ranap untuk `IMP`. Alur `submitted` → telaah apoteker (`pharmacy.rx.review`) → `reviewed` atau `rejected` → `dispensed`. Dokter penulis bisa `cancelled` selama masih `submitted`. `prescription_items`: item, jumlah, signa (aturan pakai), keterangan (waktu minum/peringatan). Satu item hanya sekali per resep.
6. **Clinical Safety Check (bagian domain 05)**: sebelum resep disimpan, server memeriksa item nonaktif, golongan narkotika/psikotropika, LASA, dan *high alert*. Bila ada peringatan, dokter wajib mengirim `safety_acknowledged: true`, kalau tidak 409 `SAFETY_CHECK_REQUIRED`. Cek alergi dan interaksi obat menyusul di domain 15 (`patient_allergies`, `drug_interactions`, `lasa_high_alert_rules`).
7. **Penyerahan FEFO**: server memilih batch di depo yang dipilih, belum kedaluwarsa (tanggal `FACILITY_TIMEZONE`), urut kedaluwarsa terdekat. Stok kurang → 409, tidak ada penyerahan sebagian.
8. **Verifikasi ganda Narkotika/Psikotropika/LASA**: resep yang memuat item tersebut wajib diserahkan oleh apoteker yang **berbeda** dari penelaah. Penelaah tercatat sebagai `verified_by` di kartu stok. Item narkotika/psikotropika juga butuh `pharmacy.narcotic.dispense` untuk diserahkan dan untuk penyesuaian stok.
9. **Etiket**: endpoint mengembalikan data etiket (identitas pasien, obat, signa, keterangan, batch, kedaluwarsa, peringatan LASA/*high alert*). Peramban mencetaknya. Tidak ada PDF di server.
10. **Laporan obat terkendali**: rekap bulanan per item narkotika/psikotropika: saldo awal, masuk, keluar, saldo akhir, dihitung dari kartu stok.
11. **`defecta_orders`**: usulan otomatis untuk item aktif yang stok belum kedaluwarsa di suatu lokasi di bawah stok minimum. Jumlah usulan = stok maksimum − stok saat ini. Alur `draft` → `ordered` → `received` (lewat penerimaan barang yang merujuk defecta) atau `cancelled`. Hanya satu defecta terbuka per item + lokasi.
12. **Zero-PHI**: audit hanya id, status, dan jumlah. Signa, catatan telaah, dan alasan penyesuaian tidak masuk audit details atau log.

## Konsekuensi

- Stok selalu bisa direkonstruksi dari kartu stok, dan kartu stok tidak bisa diubah.
- Billing obat (domain keuangan) dan pengingat minum obat via WhatsApp menyusul.
- Pemesanan ke pemasok (PO, vendor) belum ada karena tidak disebut PRD. Defecta berhenti di status `ordered`/`received`.
