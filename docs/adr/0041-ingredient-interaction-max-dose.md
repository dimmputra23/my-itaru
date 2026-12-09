# ADR-0041: Interaksi obat per zat aktif (KFA) & cek dosis maksimum (B4)

- Status: Diusulkan · 2026-12-09 · menunggu owner
- Terkait: ADR-0028 (Patient Safety), ADR-0018 (Farmasi), PRD §5 Clinical Safety Check, PRD §7 domain 15

## Konteks

ADR-0028 menyimpan interaksi per pasangan item katalog, sehingga merek lain dengan zat aktif sama tidak terdeteksi, dan belum ada cek dosis maksimum. `items_catalog.kfa_code` berisi kode produk (bisa kode kemasan/merek), bukan daftar zat aktif. Signa adalah teks bebas.

## Keputusan

1. **Master zat aktif** `active_ingredients` (PK kode KFA zat aktif, nama, `max_per_dose`/`max_per_day` + `dose_unit` opsional, CHECK: satuan wajib bila ada batas, per kali ≤ per hari). Batas = dosis maksimum dewasa umum. Belum mencakup dosis per kg BB/anak, rute, atau gangguan ginjal.
2. **Kandungan per item** `item_ingredients` (PK item+zat, `amount`+`unit` kekuatan per satuan item, keduanya atau kosong). Tabel, bukan kolom, karena ada obat kombinasi. Diganti utuh lewat `PUT /api/v1/safety/items/{id}/ingredients` (hanya item obat).
3. **Interaksi per zat** `ingredient_interactions` (pasangan berurutan a<b, pola sama dengan `drug_interactions`). Berlaku untuk semua item yang mengandung zat itu, tetapi tidak untuk zat dalam item yang sama. Interaksi per item (ADR-0028) tetap berlaku.
4. **Dosis terstruktur opsional** di resep: `prescription_items.dose_units` (satuan item per kali) + `times_per_day` (1–24), diisi berdua atau tidak sama sekali (CHECK `dose_complete`). Signa tidak diparse, supaya dosis tidak ditebak.
5. **Pemeriksaan di server** (`safety.ingredient_findings`, dipanggil `pharmacy_rx.safety_warnings`): per kali = kekuatan × dosis per kali; per hari = jumlah dosis harian semua item resep dengan zat sama. Peringatan berjenis `max_dose`; interaksi zat memakai jenis `interaction`. Peringatan masuk alur konfirmasi `SAFETY_CHECK_REQUIRED` yang sudah ada.
6. **Tanpa data, tidak dikarang:** item tanpa pemetaan zat, zat tanpa batas, dosis tidak diisi, atau satuan kekuatan ≠ satuan batas (tidak dikonversi) tidak diberi peringatan. Item itu dilaporkan di `unchecked` pada respons `POST /api/v1/pharmacy/safety-check` dengan teks "belum ada data", dan tidak memblokir resep.
7. **Tanpa seed:** master diisi apoteker lewat API, izin `safety.rules.manage`; baca juga penulis resep & penelaah. Audit hanya kode/id/jumlah/nama field. Dosis resep pasien tidak masuk audit.

## Konsekuensi

- Data kosong berarti tidak ada peringatan baru, hanya tanda `unchecked`. Efektivitas bergantung pada pengisian master oleh farmasi.
- **Menyusul:** konversi satuan (g↔mg), dosis anak/per kg BB, impor master KFA resmi, peringatan duplikasi terapi.
