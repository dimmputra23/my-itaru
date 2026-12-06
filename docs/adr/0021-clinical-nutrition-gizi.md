# ADR-0021: Gizi Klinik — skrining gizi, order diet, menu diet harian & distribusi makan (domain 08)

- Status: Diusulkan · 2026-12-06 · menunggu owner
- Terkait: PRD §4.4 butir 9 (Gizi), §5 (role Petugas Gizi), §7 domain 08, ADR-0015 (form dossier `asesmen_gizi`)

## Konteks

PRD §7 domain 08 menyebut `nutrition_assessments`, `diet_orders`, `meal_distributions`. §4.4 butir 9 meminta skrining gizi pasien dan pengaturan menu diet harian rawat inap. Asesmen Gizi lengkap (antropometri, diagnosis gizi, intervensi, monitoring) sudah ada sebagai form dossier `asesmen_gizi` (ADR-0015), jadi tidak diduplikasi. Izin `nutrition.screening.write`, `nutrition.diet_order.write`, `nutrition.meal.distribute` sudah di-seed untuk role `gizi`.

## Keputusan

1. **`nutrition_assessments` = skrining terstruktur**, bukan asesmen lengkap: metode `mst` (0–5), `nrs_2002` (0–7), `strong_kids` (0–5), skor, BB/TB opsional. **Risiko dihitung server** (MST ≥2 dan NRS-2002 ≥3 → tinggi; STRONGkids 0 rendah, 1–3 sedang, 4–5 tinggi); IMT dihitung saat baca. Risiko ≠ rendah → UI mengarahkan ke form dossier Asesmen Gizi. Untuk kunjungan aktif kelas apa pun. **Append-only** (trigger plpgsql); koreksi = baris baru `supersedes_id` (unik, kunjungan sama), tampilan memakai baris terkini.
2. **`diet_orders`**: hanya kunjungan rawat inap (IMP) aktif. Kode diet tetap (biasa, DM, rendah garam/lemak/protein/purin, TKTP, lambung, hati, cair jernih, puasa, lainnya), bentuk makanan (biasa, lunak, saring, cair), energi/protein opsional, catatan ≤500 karakter (alergi/pantangan). Satu order aktif per kunjungan (indeks unik parsial); **ganti diet = order baru** yang menghentikan order aktif dalam transaksi yang sama. Dihentikan manual lewat `/stop`. Ditulis Petugas Gizi (`nutrition.diet_order.write`); instruksi diet dokter tetap tercatat di CPPT/SOAP. Tidak menambah grant role lain.
3. **Menu diet harian** (`GET /nutrition/meal-plan?meal_time=&service_date=`): order yang berlaku pada tanggal itu menurut zona faskes (dipesan ≤ tanggal, belum dihentikan sebelum tanggal, kunjungan belum selesai sebelum tanggal); bila diet diganti di hari yang sama, hanya order terbaru. Disertai risiko skrining terakhir, status distribusi, dan **rekap porsi dapur** per diet × bentuk (tanpa diet puasa). Tanpa master menu/resep (di luar PRD).
4. **`meal_distributions`**: satu catatan per kunjungan × tanggal × waktu makan (pagi, selingan pagi, siang, selingan sore, malam). Hasil `diantar` atau `tidak_diantar` + alasan wajib. Diet puasa tidak boleh `diantar`. Hanya untuk order yang berlaku (order lama setelah ganti diet ditolak). Tanggal = hari ini atau H-1 (zona faskes). **Asupan** (habis/sebagian/sedikit/tidak dimakan) dicatat sekali, hanya untuk yang diantar.
5. Baca: `patient.read` atau salah satu izin gizi. Audit hanya id + penanda koreksi skrining; jenis diet, skor, catatan, asupan tidak masuk audit details (jenis diet bisa mengungkap diagnosis).

## Konsekuensi

- Tidak ada tabel menu/resep/bahan makanan; perencanaan bahan dapur di luar lingkup sampai PRD menambahkannya.
- Order diet tidak berhenti otomatis saat pasien pulang; menu harian menyaring lewat `encounters.ended_at`.
- Skrining salah input tidak bisa dihapus; dikoreksi dengan baris pengganti.
