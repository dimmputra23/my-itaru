# ADR-0028: Patient Safety — alergi, interaksi obat, LASA/high-alert, insiden (domain 15)

- Status: Diusulkan · 2026-12-07 · menunggu owner
- Terkait: PRD §7 domain 15, §3 alur 3B (Clinical Safety Engine), §5 RBAC, ADR-0018 (e-resep), ADR-0012 (PHI)

## Konteks

PRD §7 domain 15 menyebut `drug_interactions`, `patient_allergies`, `safety_incidents`, `lasa_high_alert_rules`. E-resep (ADR-0018) sudah punya Clinical Safety Check dari penanda katalog (`is_lasa`, `is_high_alert`, golongan) dan menunda alergi/interaksi ke domain ini. Seed `4ac394675d6b` tidak punya izin keselamatan pasien.

## Keputusan

1. **Dua izin baru:** `safety.rules.manage` (apoteker: master interaksi & LASA/high-alert) dan `safety.incident.manage` (kepala_unit / Tim KPRS: lihat semua laporan, grading, tutup). Alergi tulis = `rx.write`, `triage.write`, `vitals.write`, `nursing.care.write`, `pharmacy.rx.review`; baca juga `patient.read`. Master dibaca juga oleh `rx.write` & `pharmacy.rx.review`.
2. **`patient_allergies`**: jenis (`obat`, `makanan`, `lingkungan`, `lainnya`), tingkat (`ringan`, `sedang`, `berat`), item katalog opsional hanya untuk obat (CHECK DB). Satu alergi aktif per (pasien, item) (unik parsial). Tidak dihapus; dinonaktifkan dengan jejak siapa/kapan.
3. **`drug_interactions`**: pasangan item obat disimpan berurutan (`item_a_id < item_b_id`, CHECK + unik) sehingga A–B = B–A; tingkat `minor|moderat|mayor|kontraindikasi`; bisa dinonaktifkan.
4. **`lasa_high_alert_rules`**: LASA wajib pasangan item mirip, high-alert tanpa pasangan (CHECK DB); instruksi (mis. *tall man lettering*), `requires_double_check`. Membuat aturan menyalakan penanda katalog sehingga verifikasi ganda ADR-0018 berlaku; penanda tidak dimatikan otomatis saat aturan nonaktif (ubah lewat katalog).
5. **Clinical Safety Check** (`/pharmacy/safety-check` dengan `encounter_id` opsional dan pembuatan resep, termasuk resep telemedicine): tambah jenis `allergy` (cocok bila item sama, nama generik item alergi sama, atau teks alergen = nama/generik item) dan `interaction` (pasangan aktif dalam resep yang sama; peringatan muncul di kedua obat), plus `detail` berisi instruksi aturan. Semua tetap peringatan yang wajib dikonfirmasi dokter (`safety_acknowledged`), bukan blokir.
6. **`safety_incidents`** (IKP, PMK 11/2017): jenis `ktd|knc|ktc|kpc|sentinel`, waktu kejadian tidak di masa depan, pasien opsional (dari kunjungan bila diisi). Semua staf terautentikasi boleh melapor dan melihat laporannya sendiri. Siklus `reported → investigating (grading biru/hijau/kuning/merah) → closed (wajib hasil)`; sentinel selalu merah (CHECK DB).
7. Zero-PHI: audit hanya id, jenis insiden, grading, nama field; alergen, reaksi, kronologi, dan hasil investigasi tidak diaudit.

## Konsekuensi

- **Menyusul:** interaksi tingkat zat aktif/KFA (kini per item katalog), cek dosis maksimum, dan validasi latensi rendah di security-edge (PRD §2), batas waktu lapor 2×24 jam dan pelaporan ke KNKP, analisis RCA untuk grading merah, Patient 360 menampilkan alergi. Resep telemedicine memakai pemeriksaan alergi pasien dan interaksi yang sama dengan resep kunjungan biasa.
