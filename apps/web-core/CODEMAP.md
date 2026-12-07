# CODEMAP web-core

- `src/App.tsx` — `AppRoutes` (`/login`, `/dashboard`, `/pendaftaran`, `/pasien/:id`, `/rme`, `/rme/:encounterId`, `/sdm`, `/farmasi`), `RequireAuth` (loading/anon/unavailable/izin).
- `src/lib/api.ts` — `api` (client), `unwrap()`, `ApiFailure` (NETWORK_ERROR, EDGE_UNAVAILABLE, kode server).
- `src/lib/auth.tsx` — `AuthProvider`/`useAuth` (`/auth/me`, login, logout, `can(...)`).
- `src/lib/modules.ts` — daftar modul + izin (`permissions: []` = semua staf); `src/lib/format.ts` — tanggal WIB (`todayWib`, `formatTime`), label kelas/status/penjamin.
- `src/layout/AppShell.tsx` (navbar + breadcrumb), `src/layout/ModuleLayout.tsx` (sidebar + tab `?tab=`).
- `src/components/ui.tsx` — Button, Field, Input, Select, Card, ErrorBanner (gulir ke tampilan saat error baru), Badge.
- `src/modules/registration/` — `SearchPatient` (No. RM/NIK), `NewPatient` (+`validatePatient`), `PatientDetail` (identitas, kunjungan baru, ubah status; `NEXT_STATUS`/`STATUS_PERMS`).
- `src/modules/rme/` — `RmeHome` (cari pasien), `RmeModule` (`RmePage`: header pasien + tab label `?tab=SOAP|CPPT|Diagnosis ICD-10|Tindakan ICD-9-CM|Dossier`), `SoapTab`, `CpptTab` (verifikasi DPJP), `CodingTab` (+`CodeSearch` debounce), `DossierTab` + `DossierFields` (render field dinamis dari `/api/v1/dossier-forms`, `dossierForm.ts` konversi data), `shared.tsx`.
- `src/modules/hr/` (ADR-0017) — `HrModule` (tab `Portal Saya|Data Pegawai|Jadwal Dokter|Jadwal Shift|Persetujuan|Kehadiran|Kredensial`), `MyPortal` (profil, presensi, cuti, roster + tukar shift), `Directory` (direktori + form pegawai SDM), `Schedules` (`DoctorSchedules`), `Rosters` (grid mingguan unit), `Approvals` (`Approvals`, `AttendanceRecap`, `Credentials`), `shared.tsx` (`useMyEmployee`, `Table`, label, badge status).
- `test/` — vitest: `unwrap`, validasi pasien, alur login/izin/tab, konversi dossier, RME.
- `src/modules/pharmacy/` (ADR-0018) — `PharmacyModule` (tab `Antrean Resep|Stok|Kedaluwarsa|Kartu Stok|Katalog|Narkotika & Psikotropika|Defecta`), `Queue` (telaah, serahkan FEFO, etiket cetak `#rx-labels`), `Stock` (`Stock`, `Expiring`, `StockCards`, `ItemPicker`), `Catalog`, `Reports` (`ControlledReport`, `Defecta`), `shared.tsx` (label status, `RiskFlags`, `LOCATIONS`).
- `src/modules/icu/` (ADR-0019) — `IcuModule` (tab `Sensus ICU|Riwayat`), `Census` (+ `AdmitForm` cari No. RM → kunjungan IMP aktif), `AdmissionDetail` di `Flowsheet.tsx` (pulang ICU, flowsheet vital, ventilator, balance cairan + rekap shift, batalkan entri); `test/icu.test.tsx`.
- `src/modules/ok/` (ADR-0020) — `OkModule` (tab `Jadwal OK|Paket Operasi`), `Schedule` (+ `BookingForm`), `BookingDetail` (status intra-operasi, BMHP dari isi paket + kembali, laporan operasi oleh operator), `Packages`, `shared` (`ItemPicker`); `test/ok.test.tsx`.
- `src/modules/gizi/` (ADR-0021) — `GiziModule` (tab `Menu Diet Harian|Skrining & Order Diet`), `MealPlanView` di `MealPlan.tsx` (rekap porsi, antar/tidak diantar + alasan, asupan), `PatientNutrition` (cari No. RM → kunjungan aktif, skrining, order diet IMP, hentikan), `shared` (label diet/bentuk/waktu makan); `test/gizi.test.tsx`.
- `src/modules/cssd/` (ADR-0022) — `CssdModule` (tab `Siklus Sterilisasi|Distribusi|Master Set`), `Cycles` (kemas, mulai, indikator + masa simpan), `Distributions` (kemasan steril → unit/booking OK, terima kembali), `Sets` (master set); `test/cssd.test.tsx`.
- `src/modules/rehab/` (ADR-0023) — `RehabModule` (tab `Program & Sesi Terapi|Program Baru`), `Programs` (daftar per status → detail: sesi hadir/tidak hadir, evaluasi, tutup program), `NewProgram` (cari No. RM → kunjungan aktif → buat program), `shared`; `test/rehab.test.tsx`.
- `src/modules/rme/RxTab.tsx` — tab E-Resep RME: cari obat, Clinical Safety Check + konfirmasi, kirim/batalkan resep.
