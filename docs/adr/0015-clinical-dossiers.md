# ADR-0015: Penyimpanan dan penguncian Complete Clinical Dossier

- Status: Diusulkan · 2026-12-06 · menunggu owner
- Terkait: PRD §4 butir 4, §7 domain 02 (`clinical_dossiers`), ADR-0007 (daftar 25 form), ADR-0014 (kunci catatan klinis)

## Konteks

ADR-0007 menetapkan 25 form. Di aplikasi lama semuanya disimpan di localStorage dan skornya hardcode (legacy-gap-analysis §4). PRD minta setiap form tersimpan di server dengan penulis = user sesi, dan skor dihitung dari definisi baku.

## Keputusan

1. **Satu tabel `clinical_dossiers`** untuk 24 form. Satu baris = satu pengisian form pada satu kunjungan, dengan isi di `data` JSONB.
   - CPPT (#6) tetap di `cppt_entries` (ADR-0014). Tabel itu tidak diduplikasi di sini.
2. **Definisi form di kode** (`core_api/dossier_forms.py`). Isinya kode form, versi, izin tulis, daftar field (tipe, wajib, batas, opsi + poin) dan aturan skor + rentang interpretasi.
   - `GET /api/v1/dossier-forms` menyajikan definisi yang sama untuk dirender frontend.
   - Mengubah definisi = menaikkan `version`. Baris lama menyimpan `definition_version`.
3. **Validasi dan skor di server.**
   - Field yang tidak dikenal ditolak dan tipe/batas diperiksa saat simpan.
   - Field wajib baru diperiksa saat finalisasi, sehingga draf boleh belum lengkap.
   - Skor dan rentangnya dihitung server dari definisi. Klien tidak pernah mengirim skor.
   - Daftar `missing_required` (kode field saja) ikut dikembalikan sebagai dasar KLPCM.
4. **Siklus.**
   - Draf dibuat saat kunjungan `arrived`/`in-progress` dan hanya bisa diubah penulisnya selama kunjungan masih berjalan.
   - Draf dikunci saat finalisasi manual (wajib lengkap) atau otomatis ketika kunjungan selesai/batal. Draf yang dikunci otomatis tetap tercatat apa adanya, termasuk kekurangannya.
   - Koreksi dilakukan lewat addendum: versi lengkap baru yang merujuk baris akar dengan form dan kunjungan yang sama. Versi berlaku = addendum terbaru.
5. **Trigger DB** (pola ADR-0014):
   - Baris final tidak bisa di-UPDATE atau DELETE.
   - Kolom identitas tidak bisa diubah.
   - Addendum wajib merujuk akar final dengan kunjungan dan form yang sama.
   - TRUNCATE diblokir.
6. **Izin.**
   - Tulis memakai izin yang sudah ada di seed, per form (mis. Morse → `nursing.care.write`/`triage.write`, Resume Medis → `rme.resume.write`, Asesmen Gizi → `nutrition.screening.write`). Tidak ada izin baru.
   - Baca memakai `patient.read`.
7. **Audit.** `dossier.create|update|finalize|addendum|list|read` dengan details `form_code`/jumlah saja. Isi form, skor, dan nama penanda tangan tidak masuk audit.

## Rentang skor (perlu ditinjau owner/komite medik)

- **Morse:** 0–24 rendah, 25–44 sedang, ≥45 tinggi.
- **Humpty Dumpty:** 7–11 rendah, ≥12 tinggi.
- **Barthel (0–100, Shah 1989):** 0–20 total, 21–60 berat, 61–90 sedang, 91–99 ringan, 100 mandiri.
- **APGAR:** 0–3 berat, 4–6 sedang, 7–10 normal.
- **Nyeri (NRS/Wong-Baker/FLACC, 0–10):** 0 tidak nyeri, 1–3 ringan, 4–6 sedang, 7–10 berat.
- **Fluid balance:** total intake − total output − IWL (mL), tanpa rentang.

Rentang ini adalah data definisi, bukan logika. Komite medik bisa mengubahnya cukup dengan menaikkan versi definisi.

## Konsekuensi

- Menambah atau mengubah form tidak butuh migrasi, cukup perubahan definisi dan test.
- Tanda tangan basah/digital belum ada. Untuk sekarang, form consent mencatat nama, hubungan, dan waktu penanda tangan sebagai teks. Tanda tangan elektronik tersertifikasi (PSrE) perlu ADR tersendiri.
- Cetak + QR memakai document registry (ADR-0010-b) di fase frontend/cetak.
