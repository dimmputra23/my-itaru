# ADR-0005: PHI di VPS cloud dulu, pindah on-prem kemudian

- Status: Diterima · 2026-12-04 · owner

## Keputusan
Satu stack Docker Compose, dua target:
1. **Sekarang:** VPS region Indonesia di belakang Cloudflare (DNS/WAF + Tunnel, tanpa port inbound). Subdomain `myitaru.my.id`, `app.`, `karyawan.`, `api.`, `staging.`, `staging-api.`.
2. **Saat server RS tersedia:** core pindah on-prem dan menjadi system of record PHI. Edge cloud hanya menyimpan data publik non-PHI + inbox booking append-only (idempotency key). Konflik: core selalu menang.

## Konsekuensi
- Wajib: enkripsi at-rest, backup AES-256-GCM, WAL archiving (RPO 15 menit).
- Perlu konfirmasi kewajiban residensi data (Permenkes 24/2022, UU PDP) sebelum go-live.
