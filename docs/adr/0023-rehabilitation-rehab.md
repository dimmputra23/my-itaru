# ADR-0023: Rehabilitasi Medik — program terapi, sesi terapi, evaluasi (domain 10)

- Status: Diusulkan · 2026-12-06 · menunggu owner
- Terkait: PRD §4.4 butir 9 (Rehabilitasi Medik), §5 (role Rehab), §7 domain 10, ADR-0014 (CPPT), ADR-0015 (dossier Barthel)

## Konteks

PRD §7 domain 10 menyebut `rehab_programs`, `rehab_sessions`, `therapy_evaluations`; §4.4 butir 9 meminta program fisioterapi dan evaluasi sesi terapi. Izin `rehab.program.write` dan `rehab.session.write` sudah di-seed untuk role `rehab` (migrasi `4ac394675d6b`), jadi tidak ada izin/grant baru.

## Keputusan

1. **`rehab_programs`**: dibuat dari kunjungan aktif (rawat jalan/inap/IGD) oleh `rehab.program.write`; milik pasien (bukan kunjungan) karena sesi berlangsung lintas kunjungan rawat jalan. Jenis terapi fisioterapi/okupasi/wicara; tujuan wajib, rencana opsional, target 1–60 sesi, frekuensi 1–14×/minggu. **Satu program aktif per pasien per jenis terapi** (indeks unik parsial). Ditutup `completed` atau `stopped` (alasan wajib); CHECK DB menjaga kelengkapan penutupan.
2. **`rehab_sessions`** (append-only, trigger plpgsql): dicatat terapis (`rehab.session.write`) pada kunjungan aktif pasien yang sama; nomor urut dihitung server di bawah kunci baris program (`FOR UPDATE`, unik `program_id`+`session_no`). Hadir = durasi 5–240 menit + intervensi wajib; tidak hadir = alasan terkodekan, tanpa durasi (CHECK DB). Sesi hadir dibatasi target program (`REHAB_SESSIONS_EXHAUSTED`); perpanjangan = program baru. Koreksi lewat catatan CPPT (ADR-0014), bukan ubah baris.
3. **`therapy_evaluations`** (append-only): kemajuan (membaik/tetap/memburuk), rekomendasi (lanjut/ubah program/selesai/rujuk), nyeri NRS 0–10 opsional. Terkait opsional ke satu sesi hadir milik program yang sama (unik per sesi) atau evaluasi program umum. Boleh ditulis `rehab.session.write` atau `rehab.program.write`. Rekomendasi `selesai` tidak menutup program otomatis; penutupan tetap keputusan pemilik izin program.
4. Program tertutup tidak menerima sesi/evaluasi baru. Baca: `patient.read` atau izin rehab. Penilaian fungsional terstandar tetap di dossier `barthel_index` (ADR-0015).
5. Zero-PHI: audit hanya id + `outcome` (penutupan) / `attended` (sesi); tujuan, rencana, intervensi, nyeri, catatan tidak diaudit.

## Konsekuensi

- Tidak ada penjadwalan slot terapis/alat, tarif per sesi, atau order rehab dari dokter non-SpKFR (di luar PRD); billing menyusul domain keuangan.
- Sesi tidak bisa dikoreksi di tabel; salah catat didokumentasikan lewat CPPT.
