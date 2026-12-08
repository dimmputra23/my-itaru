# ADR-0024: Telemedicine — sesi telekonsultasi, catatan SOAP, e-resep (domain 11)

- Status: Diusulkan · 2026-12-06 · menunggu owner
- Terkait: PRD §7 domain 11, §4 (PAT-05 Konsultasi Dokter), ADR-0013 (Staff), ADR-0014 (SOAP/CPPT), ADR-0018 (e-resep farmasi)

## Konteks

PRD §7 domain 11 menyebut `telemed_sessions`, `telemed_notes`, `telemed_prescriptions`; §4 hanya menyebut "Konsultasi Dokter" di aplikasi pasien (PAT-05). Migrasi seed `4ac394675d6b` tidak memuat izin `telemed.*`. Video call butuh server media (WebRTC/penyedia pihak ketiga) yang belum tersedia.

## Keputusan

1. **Tanpa izin/grant baru.** Telekonsultasi adalah pemeriksaan dokter, jadi memakai izin dokter yang sudah di-seed: kelola sesi & catatan = `rme.soap.write`, e-resep = `rx.write`, baca = `patient.read` atau salah satu izin tadi.
2. **`telemed_sessions`**: dibuat dokter dari kunjungan aktif (`arrived`/`in-progress`) untuk dirinya sendiri (`doctor_id` = pembuat). Status `scheduled → in_progress → completed`, atau `scheduled → cancelled` (alasan wajib). CHECK DB menjaga kelengkapan waktu per status; satu sesi terbuka per kunjungan (indeks unik parsial). Mulai, catatan, resep, selesai, batal, dan video hanya oleh dokter sesi (`TELEMED_NOT_SESSION_DOCTOR`). Mulai butuh kunjungan masih aktif; selesai butuh ≥1 catatan.
3. **`telemed_notes`** (append-only, trigger plpgsql): SOAP S/O/A/P, minimal satu terisi (CHECK DB), hanya saat sesi `in_progress`. Koreksi = catatan baru.
4. **`telemed_prescriptions`** (append-only): bukan tabel resep kedua. Endpoint resep sesi memanggil `pharmacy_rx.create_prescription` pada kunjungan sesi (Clinical Safety Check termasuk alergi pasien dan interaksi obat melalui `pharmacy_rx.safety_warnings`, item nonaktif, serta antrean telaah/penyerahan farmasi tetap berlaku), lalu menautkan `prescription_id` (unik) ke sesi.
5. **Video**: `POST /telemedicine/sessions/{id}/video` membalas 503 `NOT_CONFIGURED` ("Server video telemedicine belum dikonfigurasi.") bila `TELEMED_VIDEO_BASE_URL` kosong/bukan https — tanpa mock. Bila diisi (mis. Jitsi self-hosted), server mengembalikan URL ruang `<base>/myitaru-<room_token>`; `room_token` acak 32 byte, tidak pernah ada di tampilan sesi, hanya untuk sesi `in_progress`. Tanpa kredensial API pihak ketiga; penyedia berbayar = ADR baru.
6. Zero-PHI: audit hanya id sesi/catatan/resep; keluhan, isi SOAP, alasan batal, URL ruang tidak diaudit.

## Konsekuensi

- Sisi pasien (booking daring, tautan bergabung di aplikasi pasien) menyusul domain 13 Patient Portal; saat ini tautan ruang dibagikan petugas.
- Tidak ada rekaman video, chat, tarif telekonsultasi, atau pengiriman obat (di luar PRD).
- Catatan telemedicine terpisah dari SOAP rawat jalan (ADR-0014); dokter tetap bisa menulis SOAP kunjungan bila perlu.
