# ADR-0026: Patient Portal — akun pasien, booking daring, pre-visit intake, recovery check-in (domain 13)

- Status: Diusulkan · 2026-12-07 · menunggu owner
- Terkait: PRD §7 domain 13, §4 PAT-01..PAT-04, ADR-0009 (PAT-05), ADR-0012 (PHI), ADR-0013 (gateway Staff), ADR-0017 (jadwal dokter), ADR-0025 (CRM)

## Konteks

PRD §7 domain 13 menyebut `patient_accounts`, `online_appointments`, `previsit_intakes`, `recovery_checkins`. security-edge saat ini hanya mengenal aktor `Staff`/`System` (`audit.rs`), sesi cookie staf, dan gateway yang menandatangani `x-myitaru-user` = UUID staf (ADR-0013). Belum ada paket aplikasi pasien di monorepo, dan WA gateway (`WA_SIDECAR_URL`) kosong di `.env.example`.

## Keputusan

1. **Aktor pasien terpisah dari staf.** Pasien tidak pernah memakai `staff_users`/`active_sessions`. Login pasien = OTP WhatsApp ke `patients.phone` lewat security-edge; bila WA gateway belum dikonfigurasi → 503 "belum dikonfigurasi", tanpa OTP palsu/kode tetap. Sesi pasien, endpoint OTP, dan header bertanda tangan aktor pasien (`actor_kind = patient`) dibangun di PR security-edge tersendiri (**menyusul**); PR ini tidak membuka endpoint sisi pasien agar tidak ada kode yang tak terjangkau.
2. **Sisi staf dulu, tanpa izin baru** (pola ADR-0024):
   - Akun & booking: `patient.register` (pendaftaran); batal/jadwal ulang/tidak hadir juga `queue.poli.manage`; baca juga `patient.read`.
   - Intake: tulis `patient.register` atau `triage.write`; baca juga `patient.read` (dokter).
   - Recovery check-in: tulis `nursing.care.write` atau `crm.manage`; baca juga `patient.read`.
3. **`patient_accounts`** (PAT-01): satu per pasien, dibuat petugas setelah verifikasi identitas di loket; pasien wajib aktif dan punya nomor HP (target OTP). `card_token` acak 256-bit (QR kartu digital), bisa diterbitkan ulang (token lama langsung tak berlaku). Status `active ↔ suspended` (CHECK DB).
4. **`online_appointments`** (PAT-02): slot = `doctor_schedules` (ADR-0017) + tanggal. Server memvalidasi hari ISO, masa berlaku jadwal, tanggal ≥ hari ini (zona faskes), kuota (booking `booked`/`checked_in`), satu booking aktif per pasien per jadwal-tanggal (indeks unik parsial). Nomor antrean dihitung server di bawah kunci baris jadwal. Kanal saat ini `loket`, `telepon`, `whatsapp` (`portal` ditambah bersama aktor pasien). Status `booked → checked_in | cancelled (alasan wajib) | no_show`; jadwal ulang hanya saat `booked` (nomor antrean baru).
5. **Check-in** (PAT-03): manual per booking atau pindai `card_token` di loket/kiosk petugas — hanya hari H, akun aktif, tepat satu booking `booked` hari itu (lebih dari satu → 409, pilih manual). Check-in membuat kunjungan AMB lewat `encounters.create_encounter` (poli & dokter dari jadwal), bukan jalur kedua.
6. **`previsit_intakes`** (PAT-02): satu per booking, append-only (trigger), hanya saat `booked`/`checked_in`. Isi: keluhan utama, lama keluhan (hari), alergi, obat yang sedang diminum. Layar perawat/dokter membaca intake lewat `GET /encounters/{id}/intake`.
7. **`recovery_checkins`** (PAT-04): append-only, hanya kunjungan `finished`. Kondisi (`membaik`, `sama`, `memburuk`), nyeri 0–10 opsional, kepatuhan obat, catatan, kanal (`telepon`, `whatsapp`, `kunjungan`). Daftar default 7 hari, `memburuk` di atas.
8. Zero-PHI: audit hanya id; `card_token`, keluhan, alergi, obat, catatan, kondisi, nyeri tidak diaudit.

## Konsekuensi

- **Menyusul:** OTP/sesi pasien di security-edge, endpoint sisi pasien (booking/intake/check-in mandiri, kanal `portal`), aplikasi pasien (belum ada paketnya), journey tracker real-time, unduh hasil/resume/tagihan, pengingat obat via WA (domain 17), profil keluarga/tanggungan dan nomor kartu penjamin.
- Antrean Online BPJS (PAT-05, ADR-0009) tetap terpisah dan butuh kredensial BPJS (503 bila kosong).
