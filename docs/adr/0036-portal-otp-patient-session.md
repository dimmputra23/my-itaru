# ADR-0036: Portal — OTP WhatsApp & sesi pasien di security-edge

- Status: Diusulkan · 2026-12-08 · menunggu owner
- Terkait: ADR-0002 (Alembic pemilik skema, SQLx `query!`), ADR-0010-a (audit), ADR-0013 (gateway staf), ADR-0026 (portal, keputusan 1), ADR-0030 (WA gateway)

## Konteks

ADR-0026 menunda login pasien ke PR security-edge tersendiri. security-edge baru mengenal sesi staf (`active_sessions`, cookie `myitaru_session`). WA gateway Laravel sudah punya `POST /api/v1/messages` (Bearer `WA_GATEWAY_TOKEN`, body `recipient`/`message`/`idempotency_key`).

## Keputusan

1. **Aktor & sesi pasien terpisah.** Tabel `patient_sessions` (bukan `active_sessions`) dan cookie `myitaru_patient_session` (HttpOnly, Secure, SameSite=Strict, 2 jam). DB hanya menyimpan HMAC-SHA256(`SESSION_SECRET`, token). Cookie pasien tidak pernah diterima rute staf, dan sebaliknya. Sesi berlaku hanya selama akun `active` dan pasien aktif.
2. **Identifikasi = No. RM + tanggal lahir**, OTP dikirim ke `patients.phone` yang terdaftar (diverifikasi petugas saat akun dibuat, ADR-0026). Pasien tidak pernah memasukkan nomor HP, sehingga OTP tidak bisa diarahkan ke nomor lain.
3. **Anti-enumerasi:** `POST /portal/auth/otp` selalu 202 `{challenge_id, expires_in_seconds}` dengan bentuk sama untuk data cocok, tidak cocok, dan batas tercapai. Verifikasi gagal apa pun = 401 `INVALID_OTP` yang sama.
4. **OTP:** 6 digit seragam (rejection sampling), disimpan sebagai HMAC terikat `challenge_id`, kedaluwarsa 5 menit, sekali pakai, maksimal 5 percobaan (percobaan ke-5 menggugurkan). Satu kode aktif per akun (permintaan baru menggugurkan yang lama). Rate limit 3 permintaan/akun/15 menit, dihitung di bawah kunci baris akun.
5. **WA gateway:** `WA_GATEWAY_URL` + `WA_GATEWAY_TOKEN` keduanya wajib; kosong → 503 `NOT_CONFIGURED` sebelum menyentuh DB, tanpa kode tetap/mock. Laravel 503 → 503; gagal hubung/ditolak → 502 dan tantangan digugurkan. URL hanya `http://host:port` internal (reqwest dibangun tanpa TLS, sama dengan `CORE_API_URL`). Body upstream tidak dibaca/di-log. `idempotency_key` = `challenge_id`.
6. **Zero-PHI:** No. RM, tanggal lahir, nomor HP, dan kode OTP tidak masuk log maupun audit. Audit `actor_kind = patient`, `actor_user_id = patient_accounts.id`; aksi `portal.otp.request`, `portal.login.success|failure`, `portal.logout`; `details` hanya `reason` berupa kode (`no_match`, `rate_limited`, `unknown_challenge`, `expired`, `bad_code`).
7. Skema lewat Alembic core-api (`patient_otp_challenges`, `patient_sessions`, FK `patient_accounts` CASCADE) + model ORM; security-edge memakai `query!` + `.sqlx`.

## Konsekuensi

- Kegagalan kirim WA (502/503) hanya terjadi untuk data yang cocok, dan permintaan cocok sedikit lebih lambat (kirim sinkron): enumerasi terbatas saat gateway bermasalah atau lewat timing. Diterima demi tidak berbohong soal pengiriman; dibatasi rate limit per akun. Rate limit per IP belum ada (perlu IP klien tepercaya dari proxy, menyusul bersama Cloudflare Tunnel).
- Permintaan saat batas tercapai tetap 202 tanpa kirim; pasien diminta menunggu (UI B8).
- **Menyusul (B8):** gateway meneruskan identitas pasien bertanda tangan (`actor_kind = patient`) ke core-api — format kanonik harus diubah bersama `core_api.edge_auth`; endpoint sisi pasien di core-api; kanal booking `portal`. `authenticate_patient` sudah tersedia untuk itu.
- Pembersihan baris tantangan/sesi kedaluwarsa belum ada (volume kecil; ikut job retensi bila perlu).
