# ADR-0001: Empat runtime sejak awal

- Status: Diterima
- Tanggal: 2026-12-04
- Pemutus: owner

## Konteks
PRD v4.1.0 §2 menetapkan arsitektur polyglot: TypeScript (client), Python/FastAPI (core business & AI), Rust/Axum (security & edge), PHP/Laravel (WA Gateway unofficial). Gap analysis (`docs/legacy-gap-analysis.md` §7.1) mengusulkan menunda Rust dan Laravel karena tim hanya owner + AI agent.

## Keputusan
Keempat runtime dibangun sejak awal, sesuai PRD §2.1:

| Layanan | Runtime | Tanggung jawab |
|---|---|---|
| `apps/*` | TypeScript, React 19, Vite, Tailwind | 4 pilar client |
| `services/core-api` | Python 3.12, FastAPI, SQLAlchemy 2, Alembic | Domain klinis/admin, AI, dokumen, outbox worker |
| `services/security-edge` | Rust, Axum, Tokio, SQLx | Auth & sesi, Dynamic RBAC, Clinical Safety Engine, audit trail, hardware bridge |
| `services/wa-gateway` | PHP 8.2+, Laravel | Sesi multi-device, anti-ban throttling, webhook |

## Konsekuensi
- CI wajib menjalankan 4 suite: `vitest`, `pytest`, `cargo test`, `php artisan test`.
- Batas layanan dijaga lewat kontrak OpenAPI di `packages/contracts/` (PRD §8.4).
- Satu sumber migrasi skema harus ditetapkan (Alembic vs SQLx) agar tidak ada dua pemilik tabel — keputusan terpisah.
- Biaya token/waktu lebih tinggi; diimbangi aturan Token Discipline di `CLAUDE.md`.
