# ADR-0013: security-edge sebagai gateway untuk core-api

- Status: Diterima · 2026-12-06 · owner
- Terkait: ADR-0001 (runtime), ADR-0012 (identitas pasien)

## Konteks
Endpoint domain klinis ada di core-api (Python), sedangkan login, sesi, dan RBAC ada di security-edge (Rust). core-api perlu tahu siapa pemanggil dan izinnya tanpa menduplikasi logika sesi.

## Keputusan

### Alur
1. Klien hanya bicara ke security-edge. core-api bind ke `127.0.0.1` dan tidak pernah dibuka ke publik.
2. security-edge menerima `/api/*`, memeriksa sesi (cookie) dan menghitung izin efektif, lalu meneruskan permintaan ke `CORE_API_URL` (bawaan `http://127.0.0.1:8000`).
3. Cookie dan semua header `x-myitaru-*` dari klien dibuang sebelum diteruskan. Header hop-by-hop tidak diteruskan.
4. security-edge menambahkan header identitas bertanda tangan:

| Header | Isi |
|---|---|
| `x-myitaru-user` | UUID staf |
| `x-myitaru-session` | UUID sesi |
| `x-myitaru-permissions` | izin efektif, dipisah koma, urut |
| `x-myitaru-timestamp` | detik Unix |
| `x-myitaru-signature` | base64url(HMAC-SHA256(`INTERNAL_AUTH_SECRET`, kanonik)) |

Kanonik: `v1\n{METHOD}\n{path?query}\n{timestamp}\n{user}\n{session}\n{permissions}\n{sha256(body) hex}`.

### Di core-api
- Dependency `current_staff` memverifikasi tanda tangan (perbandingan waktu konstan), selisih waktu maksimal 30 detik, dan hash body. Gagal → 401. Izin kurang → 403.
- `INTERNAL_AUTH_SECRET` kosong atau kurang dari 32 byte → endpoint ber-auth membalas 503 "belum dikonfigurasi". security-edge menolak start tanpa secret ini.
- Endpoint pasien membalas 503 bila kunci PHI (ADR-0012) belum diisi, bukan menolak start; ini menggantikan kalimat "wajib saat start" di ADR-0012.

### Batas
- Body maksimal 10 MiB. core-api tidak bisa dihubungi → 503 `CORE_UNAVAILABLE`.
- Audit aksi domain klinis ditulis core-api ke `audit_events` dengan `actor_kind = staff` dan sesi dari header.

## Alternatif yang ditolak
- **Introspeksi `/auth/me` dari core-api.** core-api terbuka ke publik dan ada hop tambahan per permintaan.
- **core-api membaca `active_sessions` sendiri.** Logika sesi yang kritis ada di dua bahasa.

## Konsekuensi
- `INTERNAL_AUTH_SECRET` harus sama di kedua layanan dan ikut kebijakan rotasi rahasia.
- Tanda tangan dengan jendela 30 detik membatasi replay, tapi tidak mencegah replay di dalam jendela itu; core-api hanya bisa dihubungi dari host yang sama.
- Streaming/upload besar menunggu desain lampiran file.
