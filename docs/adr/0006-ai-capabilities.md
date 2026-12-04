# ADR-0006: Daftar 12 kapabilitas AI

- Status: Diterima · 2026-12-04 · owner

## Keputusan
1. Clinical Decision Support (diagnosis banding & tata laksana)
2. Scribe Draft dari percakapan/suara dokter
3. AI Document Validator (kelengkapan RME)
4. AI Validator BPJS (kelayakan klaim)
5. Analisis citra radiologi
6. Analisis dokumen
7. Ringkasan riwayat Patient 360
8. Skrining intake pasien
9. Pemantauan recovery pasien
10. Pencarian referensi medis terverifikasi
11. Asisten interaksi obat untuk telaah farmasi (pelengkap Clinical Safety Engine Rust, bukan pengganti)
12. Transkripsi suara untuk Smart Voice Report

## Aturan wajib
- Model tidak tersedia → 503 `AI_UNAVAILABLE`, tidak ada template/skor palsu.
- Prompt tanpa nama pasien, NIK, atau No. RM (de-identifikasi).
- Output AI berstatus draft dan butuh persetujuan tenaga kesehatan (Checkpoint).
