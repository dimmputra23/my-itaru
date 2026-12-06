# ADR-0014: Kunci catatan klinis dan addendum

- Status: Diterima · 2026-12-06 · mengikuti PRD §5 (tanpa pilihan baru dari owner)
- Terkait: PRD §5 (Dokter: "perubahan setelah kunci sesi wajib melalui mekanisme Addendum"; Super Admin tidak dapat mengubah atau menghapus isi catatan medis), PRD §7 domain 02

## Keputusan

### SOAP (`soap_notes`)
- Dokter (`rme.soap.write`) membuat **draf** saat kunjungan `in-progress`. Draf hanya bisa diubah penulisnya.
- Draf dikunci lewat endpoint kunci, atau otomatis saat kunjungan diubah ke `finished`.
- Catatan terkunci tidak bisa diubah atau dihapus. Ini dijaga **trigger database**, jadi berlaku juga untuk admin dan akses SQL langsung.
- Perubahan setelah kunci = **addendum**: baris baru dengan `amends_id` ke catatan asli (selalu ke catatan akar, bukan addendum lain), terkunci sejak dibuat. Addendum boleh dibuat setelah kunjungan selesai.

### CPPT (`cppt_entries`)
- Setiap entri terkunci sejak dibuat; koreksi lewat addendum. Satu-satunya perubahan yang diizinkan trigger: verifikasi DPJP (`verified_by`, `verified_at`) satu kali. Endpoint menyusul.

### Diagnosis dan tindakan
- `diagnoses_icd10`: kode wajib ada dan aktif di master ICD-10 (ADR-0010-c), satu diagnosis utama per kunjungan, kode tidak boleh ganda dalam satu kunjungan. Ditambah/dihapus oleh `rme.icd.write` hanya selama kunjungan `in-progress`.
- `procedures_icd9`: kode dari master ICD-9-CM. Endpoint menyusul.

### Akses baca
SOAP dan diagnosis hanya dibaca pemegang `patient.read` (dokter, perawat/bidan), bukan petugas pendaftaran (PRD §5: akses diagnosis sensitif dibatasi). Setiap baca diaudit.

## Konsekuensi
- Salah ketik setelah kunci tidak bisa dihapus; hanya bisa diluruskan dengan addendum. Riwayat lengkap tetap terbaca.
- Koreksi diagnosis setelah kunjungan selesai (oleh koder RM) butuh keputusan terpisah.
