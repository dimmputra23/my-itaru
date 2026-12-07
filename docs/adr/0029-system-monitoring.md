# ADR-0029: System Monitoring — kesehatan layanan, hardware bridge, laju error (domain 16)

- Status: Diusulkan · 2026-12-07 · menunggu owner
- Terkait: PRD §7 domain 16, §2 (Local Hardware Bridge), §5 RBAC, ADR-0013 (identitas dari security-edge), ADR-0012 (PHI)

## Konteks

PRD §7 domain 16 menyebut `service_health_metrics`, `hardware_bridge_status`, `error_rate_logs`. Seed `4ac394675d6b` sudah punya `command_center.read` (direksi) dan `admin.settings.manage` (super_admin). Belum ada identitas mesin (API key) di repo; itu domain 17.

## Keputusan

1. **Tanpa izin baru.** Baca (`/api/v1/monitoring/overview`, riwayat, daftar) = `command_center.read` atau `admin.settings.manage`; tulis/ingest = `admin.settings.manage`.
2. **Ingest ikut pola ADR-0013**: lewat security-edge dengan identitas staf bertanda tangan HMAC. Agen hardware bridge / pengumpul metrik memakai sesi staf ber-izin `admin.settings.manage` sampai API key domain 17 tersedia.
3. **Zero-PHI by schema**: keterangan hanya kode `^[A-Z0-9_]{1,64}$` (`detail_code`, `error_code`, `top_error_code`), dicek Pydantic dan CHECK DB. Tidak ada kolom teks bebas, jadi pesan error berisi No. RM/NIK/nama tidak bisa tersimpan.
4. **`service_health_metrics`** append-only: layanan tertutup (`core-api`, `security-edge`, `wa-gateway`, `web-core`, `postgres`), status `up|degraded|down`, latensi ≥0. Ringkasan = snapshot terakhir per layanan. `POST /health-metrics/probe` = cek nyata dari core-api (round-trip `SELECT 1`), dicatat untuk `core-api` dan `postgres`; layanan lain hanya lewat ingest, tanpa nilai karangan.
5. **`hardware_bridge_status`** satu baris per perangkat (`device_code` unik), upsert per heartbeat (`PUT /hardware-bridges/{device_code}`); `error_code` hanya saat status `error` (CHECK DB). Tanpa heartbeat >5 menit ditandai `is_stale` (dihitung server).
6. **`error_rate_logs`** agregat per (layanan, awal jendela) unik, upsert; `error_count ≤ request_count` (CHECK DB), awal jendela wajib ber-zona waktu dan tidak di masa depan; laju dihitung server.
7. Ingest tidak diaudit (volume tinggi, tanpa PHI); jejaknya `recorded_by`/`reported_by` (FK staf).

## Konsekuensi

- UI `/monitoring` untuk direksi & super admin.
- **Menyusul:** identitas mesin untuk ingest (domain 17 `api_keys`), agen pengirim di security-edge/WA gateway/hardware bridge, retensi & ringkasan data lama, alert/notifikasi ambang, panel lintas cabang (B10 Command Center).
