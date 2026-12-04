# ADR-0003: PostgreSQL 16 di dev, CI, dan produksi

- Status: Diterima · 2026-12-04 · owner

## Keputusan
PostgreSQL 16 (Docker) dipakai di semua lingkungan. SQLite (PRD §2.1/§7) tidak dipakai.

## Alasan
Perilaku JSONB, enum, sequence (No. RM, nomor kwitansi), dan constraint harus identik dari dev sampai prod. PRD tidak mendefinisikan "SQLite untuk Edge".

## Konsekuensi
- `docker compose` dev menyertakan Postgres; test Python memakai testcontainers.
- Menyimpang dari PRD §7 secara sadar; disetujui owner.
