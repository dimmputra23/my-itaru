# @myitaru/web-core (Pilar 4)

- React 19 + Vite + Tailwind 4 + react-router 7. Semua panggilan lewat `src/lib/api.ts` (`@myitaru/api-client`, same-origin ke security-edge). Dev: `pnpm -F @myitaru/web-core dev` (proxy ke `EDGE_URL`, bawaan `http://127.0.0.1:8100`).
- Kegagalan API ditampilkan apa adanya (`ApiFailure` + `ErrorBanner`: kode + pesan server). Dilarang fallback data/sukses palsu.
- Tanpa PHI di localStorage/sessionStorage/log console. Sesi hanya cookie HttpOnly.
- Modul hanya ditambahkan ke `src/lib/modules.ts` bila endpoint backend-nya ada. Izin di UI hanya menyembunyikan tombol; server tetap memutuskan.
- Tata letak mengikuti aplikasi lama: navbar navy/gold, breadcrumb, `ModuleLayout` (sidebar + `?tab=`). Teks UI Bahasa Indonesia, istilah medis standar.
- Cek: `pnpm -F @myitaru/web-core typecheck test build`.
