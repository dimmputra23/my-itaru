# ADR-0030: API management and WhatsApp gateway (domain 17)

- Status: Diusulkan · 2026-12-07 · menunggu owner
- Terkait: PRD §7 domain 17, ADR-0001 (runtime/schema ownership), ADR-0004 (WA sidecar)

## Konteks

Domain 17 memerlukan `api_keys`, `external_bridge_configs`, `webhook_subscriptions`,
`wa_device_sessions`, dan `wa_message_outbox`; backlog mensyaratkan rahasia hanya disimpan
sebagai hash atau dirujuk dari environment. PRD belum tersedia pada checkout ini.

## Keputusan

1. Alembic `core-api` menjadi satu-satunya pemilik lima tabel. Laravel WA Gateway tidak membuat
   tabel atau mengakses DB utama.
2. Kunci API dibuat dengan nilai acak sekali tampil; DB hanya menyimpan SHA-256, prefix, dan
   scope izin eksplisit. Security-edge memvalidasi hash, masa berlaku, pencabutan, status pemilik,
   serta katalog scope sebelum meneruskan identitas bertanda tangan. Key tidak dapat mengelola
   key lain atau RBAC.
3. Bridge metadata menyimpan URL dan nama variabel env, bukan nilai kredensial. URL harus HTTPS,
   kecuali loopback untuk pengembangan.
4. Webhook menyimpan nama variabel `WEBHOOK_SECRET_*`; nilai rahasia tidak diterima dari API,
   ditampilkan, disimpan di DB, atau ditulis ke audit. `WEBHOOK_ALLOWED_HOSTS` membatasi tujuan
   exact-host; worker menolak alamat nonpublik, tidak mengikuti redirect, menandatangani payload
   HMAC-SHA256, dan mengirim hanya ID/jenis/waktu event serta jenis/ID resource.
5. Core API berkomunikasi dengan Laravel melalui `WA_GATEWAY_URL` dan `WA_GATEWAY_TOKEN`.
   Laravel memverifikasi token tersebut, lalu memanggil Baileys sidecar memakai
   `WA_SIDECAR_URL` dan `WA_SIDECAR_TOKEN`. Tiap konfigurasi kosong menghasilkan 503; respons
   upstream tidak disalin mentah ke klien atau log.
6. QR pairing hanya diteruskan ke pemanggil berizin dan tidak disimpan. Outbox idempotent dan
   mencatat kode error, bukan body respons upstream. Isi pesan dan nomor penerima tidak masuk
   audit/log; diagnosis tidak boleh dikirim melalui WA.
7. Izin `admin.api_keys.manage` dan `admin.wa.pair` diberikan hanya ke `super_admin`. Event
   webhook `patient.created`, `encounter.created`, dan `encounter.status_changed` masuk antrean
   pengiriman dalam transaksi audit yang sama.

## Konsekuensi

- Baileys sidecar belum tersedia. Pairing/pengiriman tetap gagal tertutup sampai semua env dan
  sidecar aktif.
- Worker webhook berjalan terpisah sebagai `python -m core_api.webhook_worker`; secret dan
  allowlist host wajib dikonfigurasi agar pengiriman dapat berjalan.
- Belum ada PRD pada checkout; rincian payload kontrak harus ditinjau owner sebelum domain 17
  dianggap final.
