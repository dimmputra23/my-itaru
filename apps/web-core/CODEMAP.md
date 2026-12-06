# CODEMAP web-core

- `src/App.tsx` — `AppRoutes` (`/login`, `/dashboard`, `/pendaftaran`, `/pasien/:id`, `/rme`, `/rme/:encounterId`), `RequireAuth` (loading/anon/unavailable/izin).
- `src/lib/api.ts` — `api` (client), `unwrap()`, `ApiFailure` (NETWORK_ERROR, EDGE_UNAVAILABLE, kode server).
- `src/lib/auth.tsx` — `AuthProvider`/`useAuth` (`/auth/me`, login, logout, `can(...)`).
- `src/lib/modules.ts` — daftar modul + izin; `src/lib/format.ts` — tanggal WIB, label kelas/status/penjamin.
- `src/layout/AppShell.tsx` (navbar + breadcrumb), `src/layout/ModuleLayout.tsx` (sidebar + tab `?tab=`).
- `src/components/ui.tsx` — Button, Field, Input, Select, Card, ErrorBanner (gulir ke tampilan saat error baru), Badge.
- `src/modules/registration/` — `SearchPatient` (No. RM/NIK), `NewPatient` (+`validatePatient`), `PatientDetail` (identitas, kunjungan baru, ubah status; `NEXT_STATUS`/`STATUS_PERMS`).
- `src/modules/rme/` — `RmeHome` (cari pasien), `RmeModule` (`RmePage`: header pasien + tab label `?tab=SOAP|CPPT|Diagnosis ICD-10|Tindakan ICD-9-CM|Dossier`), `SoapTab`, `CpptTab` (verifikasi DPJP), `CodingTab` (+`CodeSearch` debounce), `DossierTab` + `DossierFields` (render field dinamis dari `/api/v1/dossier-forms`, `dossierForm.ts` konversi data), `shared.tsx`.
- `test/` — vitest: `unwrap`, validasi pasien, alur login/izin/tab, konversi dossier, RME.
