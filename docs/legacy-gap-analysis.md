# Laporan Arsitek Utama: Rebuild MYITARU (SIMK/SIMRS)

Sumber laporan ini:
- PRD `PRD-MYITARU-2026-001` v4.1.0, dibaca utuh (307 baris).
- Peta dari 6 reader atas repo lama.
- Spot-check langsung ke `C:/Users/DIMSSK~1/AppData/Local/Temp/claude/s/518477610241/scratchpad/myapp-old`.

---

## 1. Ringkasan kondisi repo lama

**Stack yang benar-benar berjalan:**
- **Frontend:** React 19, Vite, Tailwind v4, react-router, motion, lucide, serta dua sistem toast sekaligus: `ToastContext` dan `react-hot-toast`.
- **Backend:** satu Express app (`server.ts` 2.140 baris plus `src/server/*.ts`). App ini dijalankan di Cloudflare Worker lewat `cloudflare:node` httpServerHandler. SPA disajikan dari KV.
- **Persistensi:**
  - D1 `app_state` menyimpan **seluruh koleksi sebagai satu baris JSON blob**. Polanya last-writer-wins, tanpa transaksi.
  - Ada mirror baris di `DB_PASIEN`.
  - Firestore dipakai untuk 5 koleksi, hanya bila user Firebase login.
  - Sisanya **localStorage browser**.
- **Python FastAPI** (SQLAlchemy 2, Alembic 3 migrasi) hanya aktif bila flag `PYTHON_API_ORIGIN`/`*_PROXY` diset, dan **diblokir di production**.
- **Yang tidak ada sama sekali:** Rust, Laravel, PostgreSQL produksi.

**Ukuran (hasil hitung langsung):**

| Metrik | Angka |
|---|---|
| File `.tsx` / `.ts` di `src` | 266 / 73 |
| LOC TS/TSX di `src` | 129.767 |
| LOC Python `backend/` | 4.032 (23 file .py) |
| Folder komponen | 80 |
| File SQL skema | 38 (19 domain MySQL + 19 SQLite). Total 175 `CREATE TABLE`, **0 dipakai kode** |
| File `src` yang memakai localStorage/storage | 109 |
| File `src` yang memakai `Math.random` | 51 (banyak untuk ID/No RM/kwitansi) |
| Komponen dengan `setTimeout` + `toast.success` | 47 |
| File test | 31 (`tests/`: node:test + pytest) |

**Klasifikasi fitur.** Ada 169 entri fitur dari 6 reader. Sebagian fitur tercatat di lebih dari satu reader, misalnya WA, SATUSEHAT, dan Scribe.

| Status | Jumlah | % |
|---|---|---|
| `real_backend` (terhubung ke layanan atau penyimpanan server nyata) | 31 | 18,3% |
| `partial` | 61 | 36,1% |
| `ui_with_mock_data` (localStorage/seed) | 43 | 25,4% |
| `ui_only_fake_success` (toast sukses tanpa aksi) | 31 | 18,3% |
| `stub` | 3 | 1,8% |

Rincian per area (real / partial / mock / fake / stub):

| Area | Real | Partial | Mock | Fake | Stub |
|---|---|---|---|---|---|
| backend-infra | 10 | 17 | 3 | 3 | 2 |
| public-patient | 7 | 10 | 2 | 2 | 0 |
| employee-gov | 5 | 10 | 7 | 6 | 0 |
| clinical-core | 4 | 11 | 11 | 6 | 0 |
| ancillary-pharmacy-finance | 1 | 7 | 15 | 10 | 0 |
| integrations-ai | 4 | 6 | 5 | 4 | 1 |

**Kesimpulan:** sekitar 44% fitur adalah mock atau sukses palsu. Domain klinis-penunjang (lab, radiologi, farmasi, kasir, OK, ICU) hampir seluruhnya hanya ada di localStorage. Kode yang benar-benar layak di-port hanya sedikit:
- `satuSehat.ts`
- `whatsapp.ts` dan `whatsAppGatewayRoutes.ts`
- `clinicalSafety.ts`
- Alur Scribe draft/decision
- `checkinToken.ts` (setelah fallback secret dibuang)
- Router AI Python (perilaku 503 yang jujur)
- `cloudflare/app/access.ts`

---

## 2. Matriks PRD vs repo lama

Legenda: **real** = berfungsi dengan backend nyata · **partial** = sebagian nyata dengan cacat signifikan · **mock** = seed/localStorage/sukses palsu · **missing** = tidak ada.

### 2.1 Pilar 1–3

| PRD | Status lama | Catatan | File kunci |
|---|---|---|---|
| PUB-01 Profil & Health Locator | mock | Katalog statis. Peta tidak ada di portal publik, hanya di halaman staf dan JKN mock. | `src/components/Portal/PublicHospitalPortal.tsx`, `src/data/hospitalPublicCatalog.ts`, `src/components/Common/GoogleMapsHealthLocator.tsx` |
| PUB-02 Jadwal & Antrean | partial | `totalMenunggu = waiting+2`, default `KODE-001`. Bed publik tidak ada. | `src/server/patientPortalService.ts` (`/api/public/queue-status`, `/hospital-catalog`) |
| PUB-03 Registrasi Online | partial | Pasien lama cukup pakai No RM tanpa tanggal lahir dan langsung menerima token + dossier. NIK diisi `3171`+random. Turnstile fail-open. | `patientPortalService.ts:1068-1170`, `src/server/turnstile.ts` |
| PUB-04 Verifikasi QR | partial | Checksum FNV-1a tanpa kunci dan tanpa lookup DB, jadi bisa dipalsukan. | `src/utils/qr.ts`, `src/components/Portal/VerifyDocument.tsx`, `server.ts:396` |
| PUB-05 Download Center | partial | Hanya tombol install PWA. Tidak ada APK, tidak ada aplikasi karyawan, tidak ada halaman pusat unduhan. | `src/components/PWA/PWAInstallButton.tsx`, `src/hooks/usePWAInstall.ts`, `vite.config.ts` |
| PAT-01 Akun & Kartu Digital | partial | Login No RM + tanggal lahir. Belum ada OTP WA/password, belum ada keluarga/tanggungan. Google session mempercayai email dari body request. | `src/components/Mobile/PatientMobileApp.tsx`, `src/server/patientAccountRoutes.ts` |
| PAT-02 Booking & Intake | real (dengan cacat) | Booking, cancel, reschedule, dan intake AI + red-flag sudah ada, diteruskan ke Checkpoint. | `patientAccountRoutes.ts:276-317`, `src/server/intakeRoutes.ts`, `intakeAgent.ts`, `src/components/Checkpoint/CheckpointInbox.tsx` |
| PAT-03 QR Check-in & Journey | partial | Arahnya terbalik: pasien menampilkan QR, staf yang memindai. Journey tracker per tahap tidak ada. | `src/server/checkinRoutes.ts`, `checkinToken.ts` |
| PAT-04 Riwayat, Tagihan, Recovery | partial | Recovery dan reminder WA sudah real. Dossier dan tagihan memakai item hardcode untuk RM demo. Tidak ada PDF. | `src/server/recoveryRoutes.ts`, `src/components/Mobile/patient/*` |
| PAT-05 JKN Mobile | mock (fake) | Tidak ada satu pun fetch. Semua memakai setTimeout + toast. Hanya Call SOS yang nyata. | `src/components/JKNMobile/**` |
| EMP-01 Auth & Dynamic RBAC | partial | Login SIMK sudah real (PBKDF2, HMAC, matriks role). Override per individu tidak ada. Login portal karyawan **tanpa password** dengan OTP tetap `123456`. | `src/server/staffAuth.ts`, `rolePermissions.ts`, `employeePortalGateway.ts:118,903-1143` |
| EMP-02 Roster & Tukar Shift | partial | Semua karyawan melihat template roster yang sama. Approver tidak dicek sebagai kepala unit. | `employeePortalGateway.ts:1289` |
| EMP-03 Presensi & Cuti | partial | Geofence palsu (klien mengirim koordinat pusat RS, `biometricVerified:true`). Tidak ada lampiran, tidak ada approval berjenjang. | `employeePortalGateway.ts:1401`, `EmployeeMobileApp.tsx:222` |
| EMP-04 Direktori & STR/SIP | mock | STR/SIP sintetis. Payroll dan KPI hardcode. | `employeePortalGateway.ts:165,1596-1707` |
| EMP-05 Alerts | mock | NotificationContext di-seed. SBAR dan helpdesk tersimpan, tetapi tidak ada eskalasi WA. | `src/contexts/NotificationContext.tsx` |

### 2.2 Pilar 4: 15 domain inti

| Domain | Status | Catatan | File kunci |
|---|---|---|---|
| 1 Pendaftaran | partial | Wizard 8 tab bagus. Write ke Firestore ditolak rules karena key tidak termasuk `hasOnly`. No RM dibuat dari random 4 digit. TTD consent dibuang. Endpoint server `/api/v1/patients` ada tetapi tidak dipakai UI. | `src/components/Registration/**`, `src/contexts/HospitalContext.tsx`, `server.ts:532` |
| 2 Ralan/IGD/Ranap | partial / mock | Poli: status di Firestore, SOAP di localStorage. IGD membuat triase **Merah** otomatis. Bed dan Ranap di localStorage. | `src/components/Outpatient.tsx`, `Emergency.tsx:61-72`, `BedManagement.tsx`, `Ranap/*` |
| 3 RME | partial / mock | Patient360 sebagian besar statis. Lock/TTE/addendum hanya toast. "AI Coder" ICD-10 berupa if/else. | `src/components/RME/Patient360.tsx`, `Tabs/ICD10WorkspaceTab.tsx:80-112` |
| 4 Dossier (25) | mock | 21 modal + Resume = 22. Semua localStorage. CPPT otomatis `diverifikasi:true`. | `src/components/RME/CompleteDossier/*Modal.tsx`, `CPPTModal.tsx:95-104` |
| 5 KLPCM/Berkas | mock | Empat tab memakai seed + localStorage. | `src/components/RME/Tabs/{AuditKLPCM,PelepasanInformasi,PeminjamanBerkas,RetensiMusnah}Tab.tsx` |
| 6 Lab & Bank Darah | mock / fake | LIS palsu, AI Co-Pilot palsu, QC palsu, crossmatch otomatis "Kompatibel". | `src/components/Laboratorium/*` |
| 7 Radiologi & PACS | mock / fake | Viewer canvas prosedural tanpa DICOM. Kalibrasi selalu "Passed". | `src/components/Radiologi/*`, `Bridging/OrthancBridging.tsx` |
| 8 OK | mock | localStorage. Tidak ada cek bentrok jadwal. | `src/components/KamarOperasi/*` |
| 9 ICU/Gizi/Rehab/CSSD | mock | "SOFA" bukan SOFA. CSSD tidak dipersist sama sekali. | `ICU/ICUMonitoring.tsx:233`, `Gizi/`, `Rehab/`, `CSSD/` |
| 10 Farmasi & Inventori | mock | Tanpa FEFO. Stok di-clamp ke 0. Data pasien difabrikasi (alergi `[]`). Verifikasi ganda narkotika hanya label. | `src/components/Pharmacy*`, `Pharmacy.tsx:185-299`, `NarkotikaLasaTab.tsx:82` |
| 11 Keuangan & Kasir | mock / fake | Status "Lunas" langsung diset. Kwitansi `Math.random`. Webhook QRIS tidak memverifikasi. | `src/components/Finance/*`, `server.ts:919-942` |
| 12 BPJS & Bridging | SATUSEHAT: real. BPJS: stub/fake | `satuSehat.ts` real (staging, tanpa outbox). VClaim server berupa simulasi. Semua UI bridging BPJS fake. | `src/server/satuSehat.ts`, `server.ts:811-918`, `src/components/BPJS/**`, `src/components/Bridging/**` |
| 13 WA Gateway | partial | Fonnte real + outbox + rate limit. Bukan Laravel multi-device: tidak ada QR pairing, template, maupun inbound. | `src/server/whatsapp.ts`, `whatsAppGatewayRoutes.ts` |
| 14 AI (12) | partial | Scribe dan safety real. Fallback Node diam-diam memakai template. Router Python jujur tetapi tidak aktif di prod. | `src/server/aiIntelligenceEngine.ts`, `clinicalAgentRoutes.ts`, `backend/app/routers/ai.py` |
| 15 Governance | partial / fake | Command Center dan Multi-cabang real (berbasis blob). Backup, API key, monitoring, CRM, dan SOP fake/mock. Audit trail ada empat sistem terpisah, semuanya bisa diubah. | `src/server/branchRoutes.ts`, `Backup/`, `ApiManagement/`, `Monitoring/`, `CRM/`, `Panduan/` |

### 2.3 Sembilan belas domain DB (PRD §7)

| # | Domain | Status lama | Bukti |
|---|---|---|---|
| 01 | Security & Auth | partial | Python `staff_users`, `role_permissions`, `staff_auth_audit` (Alembic 0003, tidak aktif di prod). Di Node berupa blob `inti.staffAccounts`. Tidak ada `user_permission_overrides` dan `active_sessions`. |
| 02 | Clinical Core | partial | Python dan D1 hanya punya `pasien` dan `janji_temu`. Tidak ada `encounters`, `soap_notes`, `cppt_entries`, `diagnoses_icd10`. |
| 03 | Interop SATUSEHAT | missing | `database/schemas/database_satusehat.sql` ada tetapi yatim. |
| 04 | SDM | missing (blob) | `karyawan.*` blob. |
| 05 | Pharmacy & Inventory | missing | `database_inventory.sql` (`inv_*`) yatim. |
| 06 | ICU | missing | `icu_*` SQL yatim. |
| 07 | OK | missing | `ok_*` SQL yatim. |
| 08 | Gizi | missing | `gizi_*` SQL yatim. |
| 09 | CSSD | missing | `cssd_*` SQL yatim. |
| 10 | Rehab | missing | `rehab_*` SQL yatim. |
| 11 | Telemedicine | missing | `telemed_*` SQL yatim. UI fake. |
| 12 | CRM | missing | `crm_*` SQL yatim. Keluhan di localStorage. |
| 13 | Patient Portal | partial | D1: `pre_visit_brief`, `checkpoint`, `laporan_pemulihan`, `janji_temu`. Tidak ada `patient_accounts`. |
| 14 | Multi-Branch | partial (blob) | `inti.branches`. Tidak ada `branch_configs`. |
| 15 | Patient Safety | partial | Aturan di kode (`clinicalSafety.ts`), ack berupa blob. Tabel `safety_*` yatim. |
| 16 | System Monitoring | missing | — |
| 17 | API Mgmt & WA | partial (blob) | `inti.waOutbox`. `api_*` SQL yatim. |
| 18 | Backup | missing (fake) | `server.ts:1026` mengembalikan SHA-256 dari string kosong. |
| 19 | Clinical Pathway | missing | UI `CP/ClinicalPathway.tsx` hanya memakai useState. |

---

## 3. Fitur repo lama yang TIDAK ada di PRD

PRD §9.1 melarang penambahan fitur tanpa persetujuan tertulis owner, jadi setiap butir di bawah butuh keputusan. Kolom rekomendasi berisi pendapat saya.

| Fitur lama | Rekomendasi |
|---|---|
| Multi-cabang di booking pasien (`cabang_id`, `riwayat_cabang`) | **Bawa.** Masih sejalan dengan Core-15 Multi-Branch. |
| Login Google untuk pasien | **Buang** atau tunda. PRD menetapkan OTP WA/password. Implementasi lama juga rentan account takeover. |
| Checkpoint Inbox (human-in-the-loop untuk draft AI intake/recovery) | **Bawa.** Sangat mendukung keselamatan. Perlu disetujui sebagai bagian Core-14. |
| Scribe draft → approve/reject dengan alasan + safety acknowledge dengan alasan | **Bawa.** Detail lebih lanjut dari Core-14/§5. |
| Simulator notifikasi pasien (`/api/patient/notifications/test`) | **Buang.** Bisa memalsukan hasil lab. |
| Broadcast/dispatch notifikasi pasien oleh staf (SSE + FCM legacy) | Putuskan. Kalau dipakai, ganti FCM legacy dengan FCM HTTP v1 atau Web Push. |
| Payroll, reimbursement, training, KPI/OPPE, SBAR, helpdesk di portal karyawan | Putuskan per item. SBAR relevan secara klinis. Payroll dan KPI di luar EMP-01..05. |
| ABAC + Break-Glass, maker-checker config, feature flags, SIEM viewer, integration health board | Putuskan. Break-Glass bernilai untuk RME. Sisanya bisa diringkas menjadi Audit Trail + RBAC. |
| Landing `/app-karyawan` dengan analitik CTA store | Buang. Gantikan dengan PUB-05. |
| Grounded search Google dan maps-grounding AI, health-updates 2026 | Buang health-updates (konten kalengan). Maps sebaiknya non-AI di PUB-01. Grounded search bisa masuk ke "referensi medis terverifikasi" bila disetujui. |
| AI copilot chat, HumanAI JKN | Buang, kecuali disetujui. |
| Cloudflare Bridging admin (Turnstile, R2, Tunnel, Domain) | Jadikan konfigurasi infra (env/IaC), bukan halaman UI. Turnstile tetap dipakai di form publik. |
| Duitku/APAM, Split Payment, Virtual Account di kasir | Putuskan. PRD hanya menyebut Tunai, Kartu, Transfer, QRIS. |
| UDD troli, rekonsiliasi, retur, racikan builder | UDD, retur, dan racikan wajar sebagai bagian Apotek Ranap/Ralan. Rekonsiliasi obat sudah ada di daftar form Dossier. Minta konfirmasi. |
| Manajemen mesin radiologi + kalibrasi BAPETEN | Masukkan sebagai "penjadwalan mesin" (PRD) saja. Status kalibrasi diinput manual dan jujur. |
| AI audit BPJS di layar kasir, AI DDI di telaah farmasi | Gabungkan ke Core-14 (AI Validator BPJS) dan Clinical Safety Engine. |
| Toggle facilityMode Klinik vs Rumah Sakit | **Bawa** bila disetujui. Berguna untuk klinik kecil. |
| Blueprint/DoD view, LoginSimulator, AI Clinical Insights grid, Panduan analytics | Buang. |
| Telemedicine staf dengan video | PRD hanya punya tabel domain 11 tanpa spesifikasi fungsional. Butuh spesifikasi sebelum dibangun. |
| Patient Safety incident/RCA UI | Sama: tabel ada, spesifikasi tidak. Perlu keputusan. |
| Dark mode, offline banner | Bawa (bukan fitur bisnis). |

---

## 4. Inkonsistensi dan kekosongan di PRD

1. **"12 Kapabilitas AI" hanya tertulis 9** di Core-14:
   1. CDS
   2. Scribe
   3. Document Validator
   4. Validator BPJS
   5. Analisis citra radiologi/dokumen
   6. Ringkasan Patient 360
   7. Skrining intake
   8. Recovery monitoring
   9. Referensi medis

   Jumlahnya menjadi 10 bila "citra radiologi" dan "dokumen" dipisah. Repo lama punya 12 endpoint Node dengan set yang **berbeda**: transcribe, copilot, drug-interaction, maps-grounding, health-updates, grounded-search. Tiga kapabilitas sisanya perlu ditetapkan owner.
2. **"25 Form" hanya tertulis 22.** Jadi 24 bila Informed Consent Tindakan/Operasi dan Morse/Humpty Dumpty dihitung terpisah. Repo lama: 21 form di hub + Resume = 22.
3. **Target latensi Clinical Safety Engine bertentangan:** `< 10ms` (diagram §2) vs `< 15ms` (§8).
4. **Nama tabel antrean SATUSEHAT bertentangan:** `fhir_sync_queue` (§7 domain 03) vs `satusehat_outbox` (§6).
5. **Tujuh dari 15 domain inti tidak punya tabel di §7:** Lab & Bank Darah (6), Radiologi (7), Kasir/Billing/Master Tarif/Kwitansi/Shift (11), BPJS SEP/Rujukan/Surat Kontrol/PRB/Klaim/Log (12), KLPCM/pelepasan/peminjaman/retensi (5), antrean/poli/penjamin pendaftaran (1), bangsal/bed/admisi/mutasi/triase IGD/askep (2).
6. **Tabel lain yang juga tidak ada:**
   - Audit Trail itu sendiri, padahal diwajibkan di §2, §5, dan Core-15.
   - Notifikasi/alert (EMP-05) dan OTP (PAT-01).
   - Keluarga/tanggungan (PAT-01).
   - Registry dokumen untuk QR (PUB-04).
   - Dokumen SOP (Core-15).
   - Master ICD-10/ICD-9-CM, imunisasi, grafik tumbuh kembang, tanda vital, problem list.
   - Lampiran file (EMP-03, padahal ada "AES-256 Local File Storage").
   - Hierarki unit/atasan untuk approval berjenjang (EMP-02/03).
   - Tabel identitas WA dan template pesan (Core-13 menyebut template, §7 hanya punya `wa_device_sessions` dan `wa_message_outbox`).
7. **Domain DB tanpa spesifikasi fungsional:** Telemedicine (11), Patient Safety (15: insiden), System Monitoring (16). Dengan aturan "Zero Feature Creep", UI-nya tidak boleh dibangun tanpa spesifikasi.
8. **Desain sinkronisasi cloud ↔ on-prem tidak ada.** PRD tidak menjelaskan:
   - Data apa yang tinggal di Public Edge.
   - Bagaimana booking dari Pilar 1/2 sampai ke Pilar 4.
   - Bagaimana PAT-04 membaca riwayat medis bila PHI on-prem dan RS sedang offline.
   - Aturan konflik, identitas pasien lintas sistem, dan topologi multi-cabang (satu on-prem per cabang atau pusat?).
   - Lokasi Command Center lintas cabang.
9. **Aturan offline §6 tidak lengkap.** QRIS (disebut di retry queue §2), KFA, Sertisign/BSrE, HFIS, Vedika/Veronisa, dan SIRANAP tidak punya aturan.
10. **RBAC §5 hanya punya 7 peran**, sedangkan repo lama punya 15. Peran berikut tidak ada:
    - Validator SpPK dan Sp.Rad (padahal §5 mensyaratkan validasi oleh keduanya)
    - Bidan terpisah, Gizi, Rehab/Fisioterapis, CSSD
    - Direksi/Manajemen Mutu
    - Kepala unit (approver EMP-02)
    - Peran pasien
11. **Duplikasi tanggung jawab auth.** §2.1 menaruh "gerbang autentikasi staf **dan pasien**" di Rust, sedangkan seluruh domain Patient Portal di Python. Batas layanan tidak jelas.
12. **Kelayakan PAT-05 meragukan.** Iuran/VA, REHAB cicilan, perubahan data/faskes, dan KIS Digital adalah layanan BPJS ke peserta melalui aplikasi resmi Mobile JKN. Sejauh pengetahuan saya, faskes umumnya hanya mendapat akses ke WS Antrean RS, VClaim/PCare, dan i-Care. Perlu dikonfirmasi ke BPJS saat kredensial didapat. Sebelum itu jangan dibangun dengan data palsu.
13. **PUB-05 meminta APK untuk iOS, padahal iOS tidak bisa memasang APK.** Pilihan untuk iOS: PWA, TestFlight, atau App Store.
14. **"SQLite untuk Edge" tidak didefinisikan.** Fitur Postgres (JSONB, enum, sequence, RLS) akan berbeda perilaku di SQLite.
15. **Celery disebut tanpa broker** (Redis/RabbitMQ tidak ada di stack).
16. **Rujukan ke aturan yang tidak tertulis.** §9.1 #4 menyebut "validasi payload citra radiologi" yang "terverifikasi pada fase sebelumnya", tetapi aturannya tidak ada di dokumen.
17. **PUB-03 "No RM sementara" tidak punya proses merge/dedup** (MPI) ke No RM permanen.
18. **RPO 15 menit butuh WAL archiving/PITR**, bukan sekadar `backup_schedules`. Mekanismenya tidak disebut.
19. **Zero-PHI logging (§8) vs Audit Trail** yang pasti menyimpan referensi pasien. Perlu ditegaskan bahwa audit store terpisah dari stdout/stderr dan terenkripsi.
20. **Baseline "100% Parity" mengacu pada repo yang hanya ~18% real.** Perlu ditegaskan bahwa parity berarti parity **UI/alur/terminologi**, bukan perilaku palsu.
21. **WA unofficial untuk OTP** berisiko melanggar ToS WhatsApp dan nomor bisa diblokir. PRD sendiri mengakuinya lewat syarat "Anti-Ban". Jalur OTP cadangan (SMS/email/password) belum didefinisikan.

---

## 5. Risiko keamanan dan kebersihan yang TIDAK boleh terbawa

**Secrets dan identitas:**
- Fallback secret hardcode yang membuat token staf/check-in bisa dipalsukan bila env kosong: `'myitaru-dev-staff-session-secret'` (`staffAuth.ts:50,111-113`) dan `'myitaru-dev-checkin-secret'` (`checkinToken.ts:13`).
  - **Aturan baru:** proses gagal start bila secret < 32 byte.
- Password demo (`admin123`, `rmik123`, `kasir123`) dengan hash PBKDF2 di-commit di `src/server/staffSeed.ts` dan dipakai sebagai seed live.
  - **Aturan baru:** tidak ada seed akun berpassword. Admin pertama dibuat lewat CLI bootstrap dengan `must_change_password`.
- Alamat Gmail pribadi di-hardcode sebagai super-admin (`AuthContext.tsx:67,231`, `firestore.rules:30-32`) dan sebagai link pasien demo (`patientPortalService.ts:245-247`). Jangan disalin ke repo baru.
- `docs/perkembangan myitaru.md` §6 menyebut token Fonnte, Xendit, dan aksita pernah ditempel di chat. **Rotasi token-token tersebut sebelum go-live.**
- Hal yang di-commit (risiko rendah tapi jangan dibawa):
  - `cloudflare/app/wrangler.toml`: account_id, ID D1/KV.
  - `firebase-applet-config.json` dan `public/firebase-messaging-sw.js`: Firebase web config.
- Kredensial integrasi disimpan di localStorage: VClaim secret, konfigurasi SATUSEHAT, R2 secretAccessKey, passphrase BSrE, Duitku. Penyebabnya `configStore.saveConfigFromButton` mengikis semua input.
  - **Aturan baru:** kredensial hanya di env/secret store server. UI hanya menampilkan `configured: true/false`.

**Autentikasi dan otorisasi:**
- `/api/patient/google-session` mempercayai `email` dari body request, sehingga akun pasien dan PHI bisa diambil alih.
- Booking dengan `no_rm` milik pasien lain mengembalikan token + dossier lengkap. `google_email` di body juga bisa dikaitkan permanen ke RM orang lain.
- Login portal karyawan tanpa password (cukup `divisionId` atau potongan nama). OTP tetap `123456` dikembalikan di response dan dipublikasikan di landing page. Endpoint admin gateway hanya mengecek ada-tidaknya sesi, dan proposer bisa me-review usulannya sendiri.
- Token pasien `pat_` tanpa kedaluwarsa, tanpa rate limit di `/verify`, diterima lewat `?token=`. Token staf juga diterima lewat `?staff_token=` (bocor ke log/Referer).
- Firestore rules mengizinkan `list` pasien untuk user mana pun yang emailnya terverifikasi (`firestore.rules:260`).
- Peran bisa diganti di sisi klien (role switcher di Patient360). Validasi SpPK/radiolog tidak dicek perannya.
- Turnstile fail-open bila secret tidak ada. `intakeRoutes` default ke `super_admin` bila `req.staff` kosong.

**PHI:**
- Di localStorage tanpa enkripsi: master pasien, SOAP, draft registrasi (NIK/BPJS), dossier pasien (`myitaru_patient_cached_dossier`), triase, laporan suara.
- Di log: `server.ts:54-62` mencatat setiap path `/api` (NIK ikut tercatat via `GET /bpjs/vclaim/peserta/:nikOrNoka`). Webhook QRIS mencatat invoice + nominal.
- Nama pasien dan No RM dikirim ke Gemini (CDS, SmartVoiceReport) tanpa de-identifikasi atau consent.
- Data dummy masuk produksi: sekitar 100 pasien sintetis di-upload otomatis ke Firestore saat koleksi kosong (`HospitalContext.tsx:328-396`). `/api/public/hospital-catalog` membocorkan pasangan No RM + tanggal lahir demo, yang juga merupakan kredensial login.

**Fake success (pola yang dilarang PRD §9.1 #2):**
- Bridge BPJS selalu mengembalikan `AKTIF` dan SEP palsu. Health check selalu melaporkan `READY`.
- Fallback AI diam-diam: radiologi dengan confidence 96,4 berbasis kata kunci, audit BPJS "tanpa risiko dispute", transcript kalengan. AIDocumentValidator memberi skor 85 "patuh PMK 24/2022" saat request gagal.
- Hasil klinis palsu: crossmatch "Kompatibel" otomatis, nilai LIS hardcode, QC Westgard selalu lolos, triase IGD otomatis Merah, verifikasi DPJP CPPT dipalsukan, SOFA salah label.
- Backup palsu (checksum string kosong), API key palsu (`sk_live_`), tes koneksi integrasi palsu, kasir "Lunas" tanpa gateway, kwitansi random yang berubah setiap cetak ulang.
- 47 komponen dengan pola `setTimeout` + `toast.success`. 51 file memakai `Math.random` untuk ID.

**Desain:**
- JSON-blob last-writer-wins, nomor/ID tidak unik.
- Empat sistem audit, semuanya bisa diubah.
- FCM legacy API sudah dimatikan Google.
- `express.json` 50 MB, tanpa CSP/HSTS.
- 175 tabel SQL yatim yang memberi kesan backend relasional.

---

## 6. Aset yang layak dibawa

| Aset | Path | Catatan |
|---|---|---|
| Terminologi dan copy Bahasa Indonesia | Seluruh `src/components/**` | Daftar istilah di §5 reader: No. RM, penjamin, SEP, CPPT, KLPCM, telaah resep, PIO, UDD, defecta, SIPNAP, LASA, crossmatch mayor/minor, ekspertise, Sp.PK, KNC/KTD, BMHP, kwitansi, tutup shift. Jadikan `packages/terms` (glossary + lint). |
| Envelope API | `server.ts`, `src/server/*` | `{success, message, data}` / `{success:false, code:'UPPER_SNAKE', message}`. Kode: `STAFF_AUTH_REQUIRED`, `MODULE_FORBIDDEN`, `*_NOT_CONFIGURED`, `AI_UNAVAILABLE`. |
| Pola kredensial kosong yang jujur | `src/server/satuSehat.ts`, `src/server/whatsapp.ts` + `tests/satuSehat.test.ts`, `tests/whatsapp.test.ts`, `tests/whatsAppGateway.test.ts` | Port logikanya (validasi bundle, cache token, validasi nomor 08xx/628xx, rate limit), lalu tambahkan outbox persisten dan switch env staging/prod. |
| Rule engine keselamatan klinis | `src/server/clinicalSafety.ts` + `tests/clinicalSafety.test.ts` | Port beserta test vector-nya. Dasar untuk Clinical Safety Engine. |
| Alur Scribe dan Checkpoint | `src/server/clinicalAgentRoutes.ts`, `intakeRoutes.ts`, `intakeAgent.ts` (red-flag regex), `recoveryAgent.ts`, `src/components/Clinical/ScribeDraftPanel.tsx`, `PrescriptionSafetyPanel.tsx`, `Checkpoint/CheckpointInbox.tsx` | Pola human-in-the-loop dan `data_belum_ada`. |
| System instruction AI anti-halusinasi | `backend/app/routers/ai.py`, `backend/app/ai_engine.py` | Perilaku 503 `AI_UNAVAILABLE` dan schema respons (BPJS_SCHEMA dll.). Model ID harus bisa dikonfigurasi dan diverifikasi. |
| Token HMAC check-in (tanpa fallback) | `src/server/checkinToken.ts`, `qrPng.ts` | Format `MYITARU:CHECKIN:v1:...`. |
| Isolasi host per subdomain | `cloudflare/app/access.ts`, `cloudflare/app/worker.ts` | Allowlist halaman/API per host, `noindex` untuk domain internal. |
| Model Python auth/registry | `backend/app/models.py`, `backend/alembic/versions/0001-0003`, `backend/app/routers/staff_auth.py` | Titik awal domain 01/02. Ganti PBKDF2 dengan Argon2id dan rehash saat login. |
| Matriks role dan modul | `src/data/roles.ts` (15 role), `src/data/moduleRegistry.ts`, `src/server/rolePermissions.ts` | Sumber pemetaan menu dan izin. |
| Master poli | `src/contexts/AntrianContext.tsx` (`DAFTAR_POLI`, 24 poli dengan kode 3 huruf) | Format antrean `PD-001`. |
| Skoring klinis tervalidasi | `src/components/RME/CompleteDossier/*Modal.tsx` (Morse, Humpty Dumpty, Barthel, APGAR, VAS/NRS/FLACC, fluid balance/IWL) | Pindahkan ke modul murni + unit test. Hapus nama staf hardcode. |
| Wizard registrasi 8 tab + validasi | `src/components/Registration/RegistrationForm.tsx`, `Tabs/*`, `Tabs/types.ts` | Aturan NIK 16 digit, BPJS 13 digit, HP ≥ 10 digit, nama ibu wajib untuk BPJS. Signature pad. |
| Template cetak | `src/components/Documents/HospitalDocumentSheet.tsx`, `DossierTemplates.tsx`, `Laboratorium/CetakHasilModal.tsx`, `Radiologi/LembarHasilPrint.tsx`, `Pharmacy/EtiketPrintModal.tsx`, `Finance/KwitansiTab.tsx`, `RME/ResumeMedisTemplate.tsx` | Layout dipertahankan. Nomor dan QR dibuat server (signed token + registry). |
| Peta event domain | `src/utils/interlineIntegration.ts` | Daftar fungsi (`integrateRegistration`, `integrateOutpatientSOAP`, `integrateLabValidation`, `integratePharmacyDispense`, `allocatePatientToBed`, `integrateBillingPayment`, ...). Pakai sebagai daftar event server, bukan sebagai kode. |
| Terbilang dan model dokumen | `src/utils/documentGenerator.ts` (`numberToWordsId`), `src/types/document.ts` (daftar `DocumentType`) | Buang default naratif klinis. |
| Konvensi UI | Navy `#0B1325`/gold `#C9A94E` (staf), `#0B3D91` (publik/pasien), WIB/Asia-Jakarta, IDR id-ID, tab `?tab=`, struktur `<Module>/types.ts + *Tab.tsx`, `ModuleLayout` sidebar + focus mode | Satukan ke satu toast library. |
| Bentuk respons VClaim | `server.ts:811-918` | **Hanya** sebagai referensi kontrak (`metaData{code,message}`, `response.peserta{...}`). Verifikasi ke katalog BPJS resmi. |
| Katalog lab dengan LOINC | `src/components/Laboratorium/data.ts` | Ambil struktur katalog dan kode LOINC saja. Buang data pasien. |

**Jangan dibawa sebagai data master nyata:**
- ICD-10 hanya 112 entri (`src/components/RME/Data/icdData.ts`). Impor katalog resmi ICD-10 dan ICD-9-CM.
- Wilayah parsial (`src/data/wilayahIndonesia.ts`). Pakai dataset resmi Kemendagri.
- Obat/Fornas (`src/components/Pharmacy/data.ts`). Ambil dari KFA saat kredensial SATUSEHAT ada; sebelum itu impor Fornas dari file resmi.
- Dokter/pegawai (`src/data/seedData.ts`, `dataDokterJagaLengkap.ts`, `dataPegawai.ts`). Sintetis, diisi owner.

---

## 7. Rekomendasi arsitektur repo baru

**Konteks:** tim terdiri dari owner + AI agent. Domain tetap `myitaru.my.id`. Kredensial SATUSEHAT/BPJS belum ada.

### 7.1 Bahasa: jangan mulai dengan 4 runtime

Dengan dua "developer", 4 bahasa berarti 4 toolchain, 4 suite test, dan 4 pipeline. Itu biaya terbesar tanpa nilai di awal. Usulan saya: **pertahankan batas layanan PRD sebagai kontrak, tetapi tunda runtime tambahan sampai ada kebutuhan terukur.** Setiap butir yang menyimpang dari PRD §2 butuh persetujuan tertulis owner (ADR).

| Komponen PRD | Fase awal | Kapan bahasa PRD dipakai |
|---|---|---|
| Client 4 pilar | TypeScript/React 19/Vite/Tailwind (sesuai PRD) | Sejak awal |
| Core Business & AI | Python 3.12/FastAPI/Pydantic v2/SQLAlchemy 2/Alembic (sesuai PRD) | Sejak awal |
| Auth, RBAC, Audit, Safety Engine (PRD: Rust) | Modul Python terisolasi (`core_api/security/*`) di balik interface yang sama. Argon2id (`argon2-cffi`), audit hash-chain di Postgres. | Pindah ke Rust/Axum hanya bila p95 safety > 15 ms dengan data riil, atau saat hardware bridge dibangun. |
| Hardware Bridge (serial/HL7, thermal print, Orthanc) | — | **Rust** di fase on-prem, karena memang di sinilah Rust paling bernilai (agen lokal, satu biner). |
| WA Gateway (PRD: Laravel unofficial) | Adapter `WhatsAppProvider` dengan implementasi Fonnte (sudah terbukti, `FONNTE_TOKEN` kosong → 503). | Keputusan owner: (a) engine multi-device siap pakai dalam container (mis. WAHA atau go-whatsapp-web-multidevice) di balik adapter yang sama, atau (b) Laravel sesuai PRD. Lalu (c) WhatsApp Cloud API resmi untuk OTP. Jalur unofficial berisiko diblokir dan melanggar ToS. |
| Database | PostgreSQL 16 di dev, CI, dan prod (Docker) | SQLite hanya bila "Edge" didefinisikan. Usulan: tidak dipakai. |
| Antrean background | Tabel outbox Postgres (`satusehat_outbox`, `bpjs_outbox`, `wa_message_outbox`) sebagai sumber kebenaran, dikerjakan worker. | Celery + Redis sesuai PRD bisa dipakai sebagai eksekutor. Outbox tetap di Postgres agar tahan restart dan bisa diaudit. |

### 7.2 Layout monorepo

**Tooling:** pnpm workspaces + Turborepo untuk TypeScript, `uv` untuk Python.

```
myitaru/
  apps/
    web-public/      # myitaru.my.id  (PUB-01..05)
    web-patient/     # myitaru.my.id/portal (PWA + Capacitor, PAT-01..05)
    web-employee/    # karyawan.myitaru.my.id (PWA + Capacitor, EMP-01..05)
    web-core/        # app.myitaru.my.id (Pilar 4)
  packages/
    ui/              # design system (dua tema: publik #0B3D91, staf navy/gold)
    terms/           # glossary istilah medis ID + lint teks UI
    api-client/      # GENERATED dari contracts/openapi.json (openapi-typescript + openapi-fetch)
    contracts/       # openapi.json (snapshot, direview di PR) + JSON Schema event outbox
    clinical-scores/ # Morse, Barthel, APGAR, dst. (murni, ber-test)
  services/
    core-api/        # FastAPI: domain modules /registration /rme /lab ... /security
    worker/          # outbox dispatcher (SATUSEHAT, BPJS, WA, QRIS)
    hw-bridge/       # (fase on-prem) Rust
  db/                # Alembic migrations + seed non-PHI (poli, ICD, wilayah)
  infra/             # docker-compose.{dev,cloud,onprem}.yml, Caddy/Traefik, cloudflared, backup
  docs/adr/          # keputusan arsitektur yang ditandatangani owner
```

### 7.3 Kontrak OpenAPI dan codegen

- **Code-first FastAPI, tetapi kontrak menjadi gate.** CI mengekspor `openapi.json` dan membandingkannya dengan `packages/contracts/openapi.json`. Bila berbeda, build gagal sampai snapshot di-commit. Perubahan kontrak jadi selalu terlihat di review.
- Client TS dibuat ulang otomatis. Tidak ada `fetch` manual dan tidak ada monkey-patch `window.fetch`.
- Satu skema error untuk semua endpoint.
- Integrasi selalu punya `GET /api/v1/integrations/status` → `{satusehat:{configured:false, env:'staging'}, bpjs_vclaim:{configured:false}, ...}`.

### 7.4 Integrasi dengan kredensial kosong

Env yang disiapkan (kosong):
- `SATUSEHAT_ENV=staging|production`, `SATUSEHAT_CLIENT_ID`, `SATUSEHAT_CLIENT_SECRET`, `SATUSEHAT_ORG_ID`
- `BPJS_VCLAIM_BASE_URL`, `BPJS_CONS_ID`, `BPJS_SECRET_KEY`, `BPJS_USER_KEY`
- `BPJS_PCARE_*`, `BPJS_ANTREAN_*`
- `QRIS_*`, `FONNTE_TOKEN`, `GEMINI_API_KEY`, `TURNSTILE_SECRET_KEY`

Perilaku:
- Endpoint operasi → `503 {code:'BPJS_NOT_CONFIGURED', message:'Bridging BPJS belum dikonfigurasi'}`.
- Pendaftaran pasien BPJS **tetap jalan** dengan penanda `SEP Tertunda` (PRD §6) dan masuk outbox. Ini jujur dan sesuai PRD.
- Payload SATUSEHAT (Encounter/Condition/Observation/MedicationRequest) **dibangkitkan dari data kunjungan** dan disimpan di outbox dengan status `menunggu_kredensial`. Begitu env diisi, worker mengirim dengan exponential backoff. Tidak perlu perubahan kode.
- Fungsi signature VClaim (HMAC-SHA256 `consid&timestamp`) dan dekripsi respons (AES + LZ-String) diimplementasikan dan diuji dengan vektor yang dihitung sendiri. Verifikasi ulang terhadap katalog resmi BPJS saat kredensial didapat.
- Tidak ada UI yang menampilkan kredensial.
- Startup fail-closed untuk secret internal (session, QR-signing) tetapi **tidak** untuk kredensial eksternal.

### 7.5 Model cloud vs on-prem

Kondisi saat ini: belum ada server RS on-prem, dan domain sudah di Cloudflare. Usulan:

1. **Satu stack, dua target deploy.** Docker Compose yang sama berjalan di VPS cloud (disarankan region Indonesia; konfirmasi kewajiban residensi data menurut Permenkes 24/2022 dan UU PDP) dan nanti di server on-prem.
2. **Fase cloud (sekarang):**
   - Cloudflare DNS/WAF di depan.
   - `web-public` sebagai static (Cloudflare Pages/Workers).
   - API di VPS diekspos lewat **Cloudflare Tunnel** (tanpa port inbound).
   - Subdomain: `myitaru.my.id`, `app.`, `karyawan.`, `api.`, serta `staging.` dan `staging-api.` untuk uji.
   - Worker lama tetap melayani sampai cutover per subdomain.
3. **Fase hybrid (on-prem tersedia):**
   - **On-prem adalah system of record untuk PHI.**
   - Edge hanya menyimpan data publik non-PHI (jadwal, katalog, status antrean teragregasi) yang di-push dari core, plus **inbox booking** (append-only, dengan idempotency key).
   - Core menarik inbox lewat tunnel outbound, lalu menerbitkan No RM permanen dan nomor antrean. Status "terkonfirmasi" baru tampil setelah itu, sesuai PUB-03 (No RM sementara + proses merge MPI).
   - Akses PHI dari aplikasi pasien diproksikan ke on-prem. Bila RS offline, tampil pesan jujur "layanan RS sedang tidak terjangkau" dan dossier tidak dicache di cloud.
   - Konflik: core selalu menang. Edge tidak pernah mengubah data klinis.
   - Multi-cabang: setiap cabang punya core sendiri. Command Center pusat menerima **agregat non-PHI** lewat outbox antar-cabang. Butuh keputusan owner.

### 7.6 Strategi test

- **Python:** pytest + testcontainers Postgres. Alembic upgrade/downgrade di CI. Uji matriks RBAC (peran × endpoint). Verifikasi hash-chain audit. Contract test dengan Schemathesis terhadap `openapi.json`.
- **TypeScript:** vitest + Testing Library. Playwright E2E untuk alur §3 (registrasi → poli → lab/resep → kasir → resume ber-QR).
- **Test kejujuran (wajib):**
  - Setiap integrasi dengan env kosong mengembalikan 503 `*_NOT_CONFIGURED`.
  - AI tanpa key mengembalikan 503 `AI_UNAVAILABLE`, bukan template.
- **Lint anti-slop di CI:** larang `Math.random` untuk ID; larang `setTimeout` diikuti `toast.success`; larang localStorage untuk entitas klinis; larang `TODO`/`pass` kosong (PRD §9.1).
- **Scanner Zero-PHI log:** tangkap stdout saat E2E, gagal bila ada pola NIK, No RM, atau nama pasien seed.
- **Keamanan:** gitleaks/secret scanning, CodeQL, dependabot (sudah ada di repo lama, pertahankan).
- **Rust/Laravel:** `cargo test` / `php artisan test` hanya ketika komponennya benar-benar ada.

### 7.7 Target deploy

| Lingkungan | Target |
|---|---|
| dev | `docker compose` (Postgres, core-api, worker, apps Vite) |
| staging | VPS + Cloudflare Tunnel di `staging.myitaru.my.id`. Kredensial sandbox kosong sampai tersedia. |
| production cloud | VPS terpisah. Backup terenkripsi AES-256-GCM (pgBackRest/WAL-G dengan WAL archiving untuk RPO 15 menit) dan uji restore terjadwal yang mengisi `restore_verification_logs`. |
| on-prem | Bundle Compose + `hw-bridge` Rust, installer offline, tunnel outbound ke edge |
| mobile | PWA terlebih dahulu. APK Android via Capacitor disajikan di PUB-05. iOS lewat PWA/TestFlight. |

---

## 8. Urutan pembangunan bertahap

| Fase | Isi | Kriteria keluar (semua wajib) |
|---|---|---|
| **0. Keputusan dan fondasi** | ADR untuk: (1) penundaan Rust/Laravel, (2) Postgres di dev, (3) jumlah dan daftar AI = 12, (4) daftar form = 25, (5) tabel tambahan di luar §7, (6) fitur §3 yang dibawa/dibuang, (7) model sync §7.5, (8) penyedia WA, (9) kelayakan PAT-05, (10) peran tambahan RBAC. Monorepo, CI, gitleaks, docker compose, `staging.myitaru.my.id` via tunnel. Rotasi token yang pernah bocor. | 10 ADR ditandatangani owner. `turbo typecheck test` + `pytest` hijau. Gitleaks 0 temuan. Staging bisa diakses. `GET /health` hanya melaporkan cek nyata (DB ping, status konfigurasi). |
| **1. Data, keamanan, kontrak** | Migrasi Alembic untuk 19 domain + tabel gap yang disetujui (audit, billing, lab, rad, BPJS, antrean, bed, notifikasi, OTP, registry dokumen, master ICD/wilayah/poli). Auth staf (Argon2id, sesi di `active_sessions`, cookie HttpOnly), RBAC + `user_permission_overrides`, audit trail append-only dengan hash-chain, signing service QR. Seed non-PHI. | upgrade/downgrade bersih. Test RBAC untuk semua peran. Manipulasi audit terdeteksi oleh verifier. Server menolak start tanpa secret. Tidak ada data pasien atau password di seed. Snapshot OpenAPI ter-commit dan client TS ter-generate. |
| **2. Adapter integrasi kredensial kosong** | SATUSEHAT (port `satuSehat.ts` + switch env + outbox + builder FHIR), VClaim/PCare/Antrean client, WA adapter (Fonnte), QRIS adapter + webhook bertanda tangan di luar gate staf, KFA, Turnstile fail-closed di prod, worker outbox dengan backoff dan TTL (OTP kedaluwarsa dibatalkan). Halaman status integrasi. | Dengan env kosong semua operasi mengembalikan 503 `*_NOT_CONFIGURED`. Test backoff/TTL lulus. Mengisi env di staging tidak butuh perubahan kode. Unit test signature BPJS lulus. |
| **3. Pendaftaran dan master** | Core-1 (wizard 8 tab, consent + TTD tersimpan, Talk-to-Text, gelang/antrean QR, Patient Flow), master poli/dokter/jadwal/penjamin, nomor antrean per poli per hari, MPI/dedup NIK. Pasien BPJS memakai penanda `SEP Tertunda`. | No RM dari sequence DB, unik pada uji konkuren. E2E registrasi lulus. 0 localStorage untuk PHI. p95 simpan < 100 ms di staging. |
| **4. Pelayanan dan RME** | Core-2 poli/IGD (triase input manual), Core-3 Patient 360, SOAP/CPPT dengan kunci + Addendum, ICD-10/9 dari katalog resmi, Clinical Safety Engine (port `clinicalSafety.ts`), Scribe/CDS/Voice dengan 503 jujur dan consent. | Catatan tervalidasi tidak bisa diubah, termasuk oleh Super Admin (test). Resep tanpa safety check ditolak. p95 safety < 15 ms. AI mati → 503, bukan template. Prompt AI tanpa nama/No RM. |
| **5. Penunjang dan farmasi** | Core-6 lab (worklist, flag kritis, validasi SpPK, QC input manual + aturan Westgard nyata, bank darah dengan hasil crossmatch wajib diinput), Core-7 radiologi (order, jadwal mesin, ekspertise + validasi Sp.Rad; viewer DICOM via Orthanc/DICOMweb bila server tersedia, kalau tidak "PACS belum terhubung"), Core-10 farmasi (e-resep, telaah, etiket, FEFO batch, kartu stok, defecta, narkotika/LASA dengan verifikasi ganda dua user berbeda). | Hasil `Draft` tidak tampil ke pasien sebelum divalidasi. Dispensing melebihi stok ditolak. Pengeluaran narkotika tanpa verifikator kedua ditolak. Semua lulus test. |
| **6. Kasir dan BPJS klaim** | Core-11 (akumulasi otomatis dari event layanan, Master Tarif, pembayaran Tunai/Kartu/Transfer/QRIS lewat webhook terverifikasi, kwitansi bernomor urut, tutup shift dari sesi login), Core-12 klaim, SEP tertunda, log VClaim. | Status "Lunas" QRIS hanya berasal dari webhook bersignature valid (test). Nomor kwitansi berurutan dan stabil saat cetak ulang. Kasir tidak bisa mengubah item klinis. |
| **7. Portal publik dan aplikasi pasien** | PUB-01..05 (peta faskes, jadwal, bed agregat, registrasi online, verifikasi QR ke registry server, download center), PAT-01..04 (OTP/password, keluarga, kartu QR, booking, intake ke Checkpoint, scan QR kedatangan, journey tracker, PDF hasil terproteksi, recovery + reminder). PAT-05 hanya sebatas yang diizinkan ADR #9. | Brute-force login dibatasi (rate limit + lockout). Token berumur pendek. Tidak ada PHI di localStorage. Dokumen palsu gagal diverifikasi. Pesan WA tanpa diagnosis sensitif (test template). |
| **8. Aplikasi karyawan** | EMP-01..05: roster per unit, tukar shift dengan approval kepala unit, presensi dengan geolokasi perangkat nyata (validasi server, bukan input klien), cuti + lampiran + approval berjenjang, direktori dan alert STR/SIP, alert real-time + eskalasi WA. Satu tabel identitas staf (tidak ada direktori kedua). | Approver di luar hierarki ditolak. Presensi di luar geofence ditolak di server. Alert hasil kritis lab sampai < 60 detik di staging. |
| **9. Ranap dan unit khusus** | Admisi, bed, mutasi, askep. OK (booking dengan cek bentrok), ICU (skor sesuai definisi atau dilabel apa adanya), Gizi, Rehab, CSSD. Dossier lengkap (daftar ADR #4). Clinical Pathway. | Setiap form tersimpan di server dengan penulis = user sesi. Status kelengkapan dihitung, bukan hardcode. KLPCM menghitung dari data nyata. |
| **10. Governance** | Command Center, analitik eksekutif, multi-cabang, CRM keluhan/survei, SOP, manajemen API key (hash + scope), monitoring dari metrik nyata, backup terenkripsi + uji restore otomatis. | Restore drill berhasil dan tercatat. RPO ≤ 15 menit dan RTO ≤ 30 menit terbukti di staging. Angka dashboard bisa ditelusuri ke query. |
| **11. On-prem dan hybrid** | Bundle on-prem, sync edge↔core (§7.5), `hw-bridge` Rust (thermal print, LIS serial/HL7, Orthanc), eksekusi keputusan WA engine. Cutover subdomain dari Worker lama, arsipkan repo lama. | Uji putus internet: pelayanan inti tetap jalan, outbox terkirim saat pulih, booking edge tidak hilang/ganda. `cargo test` hijau. |
| **12. Go-live integrasi** | Isi kredensial SATUSEHAT staging → uji → production. BPJS dev → production. QRIS acquirer. | Payload SATUSEHAT diterima server staging Kemenkes. SEP nyata terbit di lingkungan uji BPJS. Laporan status menyebut jujur: (a) komponen tersambung, (b) hasil test, (c) batas tersisa (PRD §9.2.3). |

**Catatan urutan:** fase 7 (publik/pasien) bisa berjalan paralel dengan fase 4–6 setelah fase 3 selesai, karena hanya bergantung pada master jadwal dan pendaftaran. Aturan PRD "satu domain tuntas DB → backend → test → UI" tetap berlaku di setiap fase.