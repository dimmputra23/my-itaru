# ADR-0040: Portal — identitas pasien di gateway & endpoint sisi pasien (B8)

- Status: Diusulkan · 2026-12-09 · menunggu owner
- Terkait: ADR-0013 (gateway staf), ADR-0026 (portal), ADR-0034 (zona cabang), ADR-0036 (OTP & sesi pasien), ADR-0015 (dossier)

## Konteks

ADR-0036 menyiapkan sesi pasien (`patient_sessions`, cookie `myitaru_patient_session`) dan `authenticate_patient`, tetapi gateway `/api/*` hanya meneruskan identitas staf. Kolom pelaku (`encounters.created_by`, `online_appointments.booked_by/closed_by`, `previsit_intakes.recorded_by`) wajib staf. Domain laboratorium/radiologi dan billing belum ada.

## Keputusan

1. **Satu gateway, dua domain tanda tangan.** Rute `/api/v1/patient/*` di security-edge hanya menerima cookie pasien (`authenticate_patient`); rute `/api/*` lain tetap hanya staf/API key. Header `x-myitaru-patient-account`, `x-myitaru-session`, `x-myitaru-patient` ditandatangani dengan string kanonik yang sama tetapi berawalan `patient-v1` (staf tetap `v1`). Tanda tangan pasien tidak pernah lolos `current_staff`, dan sebaliknya. core-api: dependency `Patient` (`edge_auth.current_patient`). Tidak ada jalur auth kedua.
2. **Pelaku berpasangan.** Kolom staf menjadi nullable dan ditemani kolom `*_account` (FK `patient_accounts`), dengan CHECK `num_nonnulls(staf, akun) = 1`; lifecycle booking memakai pasangan `closed_by/closed_by_account`. Kanal booking `portal` ditambahkan. Audit `actor_kind = patient`, `actor_user_id = patient_accounts.id` (ADR-0036).
3. **Satu jalur logika.** Booking pasien memakai `portal._slot` (kunci jadwal, nomor antrean server, kuota, duplikat); intake `portal.add_intake` (append-only); check-in `portal.check_in` → `encounters.open_encounter` (dipakai juga `POST /encounters`). Baris milik pasien lain = 404.
4. **Check-in mandiri** hanya pada tanggal booking, dari 60 menit sebelum jam mulai praktik sampai jam selesai, di zona cabang poli (ADR-0034), agar kunjungan `arrived` tidak dibuat dari rumah.
5. **Unduhan hanya bila datanya ada.** Resume medis = dossier `resume_medis` final terbaru dari kunjungan `finished` milik pasien (JSON berlabel; dicetak/simpan PDF di peramban); belum ada → 404. Hasil lab/radiologi dan tagihan → 501 `PORTAL_NOT_AVAILABLE`, tanpa data contoh.
6. Zero-PHI: audit hanya id (`portal.appointment.create|cancel|check_in`, `portal.intake.create`, `portal.resume.read`, `encounter.create`); isi intake/resume tidak diaudit atau di-log.
7. UI pasien di web-core `/portal-pasien` (login OTP, booking, intake, check-in, riwayat + resume, status hasil/tagihan); tanpa paket aplikasi baru.

## Konsekuensi

- Jadwal ulang oleh pasien belum ada (batal lalu booking ulang). Pasien tidak melihat kunjungan cabang lain secara terpisah (semua kunjungannya tampil).
- Unduh hasil lab/radiologi dan tagihan menunggu domain masing-masing; endpoint 501 diganti saat domain dibangun.
- PDF bertanda tangan/QR (ADR-0010-b) untuk resume belum dipakai; cetak peramban hanya salinan informatif.
