# ADR-0004: Laravel WA Gateway + sidecar Baileys

- Status: Diterima · 2026-12-04 · owner

## Keputusan
`services/wa-gateway` (Laravel) memegang sesi per nomor, templat pesan, antrean anti-ban (jeda acak, kuota harian, rotasi perangkat), webhook balasan, dan outbox. Socket WhatsApp multi-device dijalankan sidecar Node kecil berbasis Baileys yang hanya diakses Laravel lewat jaringan internal.

## Risiko (diterima owner)
- Jalur unofficial melanggar ToS WhatsApp; nomor bisa diblokir permanen.
- Mitigasi: adapter `WhatsAppProvider` di Laravel agar bisa diganti ke Cloud API resmi tanpa ubah pemanggil; OTP punya jalur cadangan (password); tidak ada diagnosis sensitif di badan pesan (PRD §8.2).
