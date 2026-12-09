# E2E lintas layanan (D1)

`scripts/e2e.mjs` menguji stack nyata lewat security-edge: satu baris `PASS`/`FAIL`/`SKIP` per langkah, exit 1 bila ada `FAIL`. Tanpa dependensi (Node ≥20, `fetch` bawaan).

Langkah: health edge → login staf pendaftaran & admin (cek izin) → buat pasien → kunjungan EMER → kunjungan muncul di daftar → audit verify utuh → status BPJS/SATUSEHAT (`SKIP`, alur upstream butuh kredensial sandbox) → OTP portal (`503` tanpa `WA_GATEWAY_URL`/`TOKEN`, `202` bila diisi + `E2E_OTP_PHONE`) → input OTP tak valid ditolak → `/api/v1/patient/*` menolak cookie staf & tanpa sesi (ADR-0040) → `/portal/auth/me` 401 → web-core hasil build tersaji → health WA gateway → B4 (ADR-0041): master zat aktif + kandungan item + interaksi zat sintetis, safety-check interaksi per zat, item tanpa data `unchecked`, dosis maksimum per kali/hari (`SKIP` bila admin tanpa `pharmacy.stock.manage`/`safety.rules.manage`/`rx.write`) → logout.

Script menulis pasien, kunjungan, dan master obat/zat aktif sintetis (kode berawalan `E2E`). **Jalankan hanya di DB dev/staging, jangan produksi.** Output tidak memuat password, cookie, nama, No. RM, atau NIK.

## Menjalankan

1. Postgres + `uv run alembic upgrade head` (core-api).
2. Akun: `security-edge create-admin <user> "<nama>"` (super_admin, punya `audit.read`). Staf pendaftaran (`pendaftaran_rm`, punya `patient.register`) disiapkan DBA; belum ada API pembuatan staf, dan admin tidak bisa memberi override ke dirinya sendiri.
3. Jalankan layanan dengan env dari `.env` (lihat `.env.example`):
   - core-api: `uv run core-api` (127.0.0.1:8000)
   - security-edge: `cargo run` (127.0.0.1:8100)
   - web-core: `npm run build` lalu `node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 4173` (dev server ditolak: harus hasil build)
   - WA gateway: `php artisan serve --host=127.0.0.1 --port=8200`
4. Jalankan:

```powershell
$env:E2E_STAFF_USERNAME="..."; $env:E2E_STAFF_PASSWORD="..."; $env:E2E_ADMIN_USERNAME="..."; $env:E2E_ADMIN_PASSWORD="..."; $env:WA_URL="http://127.0.0.1:8200"; node scripts/e2e.mjs
```

Env opsional: `EDGE_URL` (default `http://127.0.0.1:8100`), `WEB_URL` (`:4173`), `WA_URL` (`:8000`), `WA_GATEWAY_URL`/`WA_GATEWAY_TOKEN` (samakan dengan env security-edge; menentukan OTP diharapkan 503 atau 202), `E2E_OTP_PHONE` (nomor uji milik tim).

Belum ada job CI: stack penuh (Rust + PHP + Python + build web) plus provisioning staf pendaftaran butuh langkah DBA; tambahkan saat ada fixture provisioning resmi.
