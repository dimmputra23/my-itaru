# Backlog MYITARU — papan klaim tugas

Sumber: PRD v4.1.0 §7 (19 domain), bagian "Menyusul" ADR 0016–0028, `.claude/state.md`.
Satu tugas = satu branch `feat/<slug>` dari `main` = satu PR.

## Status

| Tanda | Arti |
|---|---|
| `[ ]` | Belum dikerjakan — boleh diklaim |
| `[~]` | Sedang dikerjakan — **jangan disentuh**; lihat kolom Pemegang |
| `[x]` | Selesai — PR sudah di-merge |

## Cara klaim (wajib, agar tidak menabrak)

1. `git pull origin main`, cari tugas `[ ]` yang semua **Tergantung**-nya sudah `[x]`.
2. Ubah baris itu jadi `[~]`, isi **Pemegang** (`nama-agen · feat/<slug> · YYYY-MM-DD`).
3. Commit **hanya file ini** langsung ke `main`: `git commit -m "chore(backlog): klaim <ID>"` lalu `git push origin main`.
   Bila push ditolak (orang lain klaim duluan): `git pull --rebase origin main`, cek ulang barisnya; bila sudah `[~]`, pilih tugas lain.
4. Baru setelah itu buat branch kerja dan mulai.
5. Di PR kerja, ubah baris jadi `[x]` + isi kolom **PR**; tanda `[x]` resmi saat PR di-merge.
6. Batal/berhenti: kembalikan ke `[ ]` dan kosongkan Pemegang (commit ke `main`).

Klaim `[~]` tanpa commit baru di branch-nya lebih dari 3 hari boleh dianggap terlantar; tanya owner sebelum mengambil alih.

## Aturan teknis (ringkas; detail di `CLAUDE.md` root + `<paket>/CLAUDE.md` + `<paket>/CODEMAP.md`)

- Pola acuan (domain 15): `services/core-api/src/core_api/safety.py`, `models/safety.py`, `tests/test_safety.py`, `apps/web-core/src/modules/safety/SafetyModule.tsx`, `apps/web-core/test/safety.test.tsx`, `docs/adr/0028-patient-safety.md`.
- **Selesai** = model + migrasi `alembic revision --autogenerate` (direview, `alembic check` bersih) + API FastAPI + pytest + ADR baru + regen `contracts/openapi/core-api.json` (`python -m core_api.openapi_export`) & `packages/api-client` (`npm run -s generate`) + UI web-core + vitest + update CLAUDE.md/CODEMAP paket + `.claude/state.md`.
- Dilarang: mock sukses palsu (tanpa kredensial → 503 "belum dikonfigurasi"), PHI di log/audit, fitur di luar PRD §4 & §7 tanpa persetujuan owner.
- Nama model Pydantic unik lintas modul; file newline LF; cek izin di seed `4ac394675d6b` sebelum menambah izin baru.
- Nomor ADR: ambil nomor berikutnya yang belum dipakai di `docs/adr/` saat membuat PR (kolom ADR di bawah hanya usulan).

## A. Domain baru (PRD §7) — boleh paralel

| Status | ID | Tugas | Tabel / cakupan | Tergantung | ADR | Pemegang | PR |
|---|---|---|---|---|---|---|---|
| `[x]` | A1 | Domain 16 System Monitoring | `service_health_metrics`, `hardware_bridge_status`, `error_rate_logs` (izin `command_center.read`) | – | 0029 | claude · feat/system-monitoring · 2026-12-07 | #33 |
| `[x]` | A2 | Domain 17 API Management & WA Gateway (core-api + Laravel WA Gateway) | `api_keys`, `external_bridge_configs`, `webhook_subscriptions`, `wa_device_sessions`, `wa_message_outbox` (secret hanya hash/env; izin `admin.api_keys.manage`, `admin.wa.pair`) | – | 0030 | claude · dimmputra23-api-management-wa-gateway · 2026-12-07 | #35 |
| `[x]` | A3 | Domain 18 Disaster Recovery | `backup_schedules`, `backup_archives`, `restore_verification_logs` (izin `admin.backup.manage`) | – | 0031 | claude · feat/disaster-recovery · 2026-12-07 | #34 |
| `[x]` | A4 | Domain 19 Clinical Pathway (tertaut kunjungan/RME) | `pathway_templates`, `pathway_steps`, `pathway_variances` | – | 0032 | claude · feat/clinical-pathway · 2026-12-07 | #36 |

## B. Lanjutan domain yang sudah ada

| Status | ID | Tugas | File utama | Tergantung | Pemegang | PR |
|---|---|---|---|---|---|---|
| `[x]` | B1 | Patient Safety: cek alergi & interaksi di resep telemedicine | `telemedicine.py` (pakai `pharmacy_rx.safety_warnings`) | – | claude · dimmputra23-telemedicine-safety-checks-b1 · 2026-12-07 | #38 |
| `[x]` | B2 | Patient Safety: alergi tampil di Patient 360 / RME | `apps/web-core/src/modules/rme/` | – | claude · feat/rme-allergy-banner · 2026-12-07 | #37 |
| `[x]` | B3 | Patient Safety: penanda batas lapor insiden 2×24 jam + formulir RCA grading merah | `safety.py`, `models/safety.py` | B1 | claude · feat/safety-deadline-rca-b3 · 2026-12-09 | #46 |
| `[x]` | B4 | Patient Safety: interaksi per zat aktif/KFA + cek dosis maksimum | `safety.py`, `pharmacy_rx.py` | B3 | claude · feat/safety-ingredient-b4 · 2026-12-09 | #49 |
| `[x]` | B5 | Multi-Branch: kolom `branch_id` di kunjungan/stok/staf/poli + pelingkupan akses per cabang | `encounters.py`, `pharmacy.py`, `hr.py`, `masterdata*.py` | – | claude · feat/multi-branch-scope · 2026-12-08 | #40 |
| `[x]` | B6 | Multi-Branch: `timezone` cabang gantikan `FACILITY_TIMEZONE`; kunjungan otomatis saat transfer `completed` | `branches.py`, `hr.py` (`facility_today`) | B5 | claude · claude/branch-timezone-b6-6a1fb0 · 2026-12-08 | #43 |
| `[x]` | B7 | Portal: OTP & sesi pasien di security-edge (Rust) | `services/security-edge/` | – | claude · claude/portal-otp-b7-bfb042 · 2026-12-08 | #45 |
| `[x]` | B8 | Portal: endpoint sisi pasien (booking/intake/check-in mandiri, unduh hasil/resume/tagihan) | `portal.py` | B7 | claude · feat/portal-patient-b8 · 2026-12-09 | #48 |
| `[x]` | B9 | Portal: pengingat obat via WA | `portal.py`, WA gateway | A2 | copilot · feat/wa-medication-reminders · 2026-12-08 | #41 |
| `[x]` | B10 | Dashboard lintas cabang / Command Center | web-core dashboard | A1, B5 | claude · feat/command-center-b10 · 2026-12-09 | |

Hindari tabrakan file: B1–B4 menyentuh `safety.py` (kerjakan berurutan); B5/B6 menyentuh `encounters` — jangan paralel dengan tugas lain yang mengubah kunjungan.

## C. Utang teknis

| Status | ID | Tugas | Tergantung | Pemegang | PR |
|---|---|---|---|---|---|
| `[x]` | C1 | security-edge: SQLx ke `query!` + `sqlx prepare` (ADR-0002) | – | Copilot · dimmputra23-sqlx-compile-time-queries-c1 · 2026-12-08 | #42 |
| `[x]` | C2 | Role DB produksi INSERT/SELECT-only untuk tabel audit | – | claude · dimmputra23-audit-database-role-c2 · 2026-12-07 | #39 |
| `[x]` | C3 | Kebijakan & job masa simpan audit | C2 | claude · claude/audit-retention-c3-e3f8aa · 2026-12-08 | #44 |

## D. Penutup

| Status | ID | Tugas | Tergantung | Pemegang | PR |
|---|---|---|---|---|---|
| `[x]` | D1 | E2E lintas layanan stack nyata (core-api, security-edge, WA gateway, web-core) — satu script PASS/FAIL per langkah | A1–A4, B1–B10, C1–C3 | claude · feat/e2e-stack-d1 · 2026-12-09 | #50 |
| `[ ]` | D2 | E2E: langkah B4 (interaksi per zat aktif + dosis maksimum) di `scripts/e2e.mjs` | D1, B4 | | |
| `[ ]` | D3 | Kelola akun staf (buat/nonaktif/reset password/ganti peran) di security-edge + UI admin — **tunggu persetujuan owner** (cakupan PRD §5) | – | | |
| `[ ]` | D4 | Job CI opsional E2E stack penuh (`workflow_dispatch`) | D1, D3 | | |

## F. Celah UI web-core (backend sudah ada, belum ada layar)

| Status | ID | Tugas | Endpoint | Tergantung | Pemegang | PR |
|---|---|---|---|---|---|---|
| `[ ]` | F1 | Admin integrasi (ADR-0030): API key, webhook, external bridge, perangkat WA + outbox | `/api/v1/admin/*` | – | | |
| `[ ]` | F2 | SATUSEHAT: status, antrean kirim + retry; status integrasi BPJS/AI | `/api/v1/satusehat/*`, `/api/v1/integrations/status` | – | | |
| `[ ]` | F3 | Keamanan: verifikasi rantai audit + override izin per pengguna | `/admin/audit/verify`, `/admin/users/{id}/overrides` (security-edge) | – | | |

## F. Celah UI web-core (backend sudah ada, belum ada layar)

| Status | ID | Tugas | Endpoint | Tergantung | Pemegang | PR |
|---|---|---|---|---|---|---|
| `[x]` | F1 | Admin integrasi (ADR-0030): API key, webhook, external bridge, perangkat WA + outbox | `/api/v1/admin/*` | – | claude · feat/admin-integrations-f1 · 2026-12-09 | #53 |

## E. Khusus owner (bukan untuk agen)

- [ ] Staging via Cloudflare Tunnel
- [ ] Rotasi token Fonnte / Xendit / aksita
- [ ] Isi kredensial BPJS / SATUSEHAT di env
- [ ] Nomor WA uji tim (`E2E_OTP_PHONE`) + gateway WA staging untuk uji OTP portal sampai sesi pasien

## Selesai (riwayat)

| ID | Tugas | PR |
|---|---|---|
| D01–D14 | Fase 0–3l (keamanan, pasien/RME, SATUSEHAT, SDM, farmasi, ICU, OK, gizi, CSSD, rehab, telemedicine, CRM, portal staf, multi-cabang) | #1–#30 |
| D15 | Patient Safety (ADR-0028) | #31 |
