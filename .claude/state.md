# State (maks 2 KB, perbarui tiap subtugas selesai)

- Tujuan: C1—SQLx compile-time query validation di security-edge; zero-PHI tetap wajib.
- Riwayat: PR #1–#39 merged; A1–A4, B2, C2 selesai. B1 dan B5 masih dikerjakan sesi lain.
- C1: branch `dimmputra23-sqlx-compile-time-queries-c1`, PR #42; SQLx macros + metadata `.sqlx`; Alembic tetap pemilik skema (ADR-0002).
- C2: production audit runtime memakai `myitaru_audit_writer` (PR #39, ADR-0010-a).
- Verifikasi C1: PostgreSQL 16 terisolasi + Alembic head; 43 tes lulus; fmt, Clippy, dan `cargo sqlx prepare --check` lulus.
- Berikut: PR #42 terbuka; task C1 tetap `[~]` di main sampai merge, lalu tandai `[x]` dan mulai sesi baru.
