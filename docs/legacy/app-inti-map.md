# Peta App Inti lama (db-inti.myitaru.my.id)

Acuan tata letak & alur untuk `apps/web-core`. Dipetakan 2026-12-07 (read-only, akun owner). Data contoh di aplikasi lama tidak disalin.

## Gaya visual
- Font **Plus Jakarta Sans**; body terang `slate-50`; kartu putih `rounded-3xl`, border `slate-200`; dark mode ada.
- Header sticky navy `#08121E/95` + `backdrop-blur`, border bawah gold `#C9A94E/25`.
- Header berisi: logo + "MYITARU SIMK · <nama fasilitas>", **Direktori Modul** (mega-menu, Ctrl+K), pintasan (Dashboard, Alur Pasien, RME Pasien, Checkpoint, Command Center), cari pasien/aksi, AI & Tools, notifikasi, chip user (nama, "Mode Klinik · <peran>").
- Login: pilih **Mode Klinik / Rumah Sakit** (mode Klinik menyembunyikan modul RS).

## Dashboard
Sapaan + jam, kartu indikator, antrean poli hari ini, lalu **launcher kartu modul per kategori** dengan kolom cari. Tiap kartu: ikon, nama, "N Layanan".

## Halaman modul (pola umum, `/modul/<id>?tab=<submenu>`)
- Breadcrumb: Dashboard / Kategori / Modul / Submenu, tombol Blueprint & Kembali.
- Sidebar kiri `w-72` putih `rounded-2xl`: judul modul + kategori, cari menu, submenu dikelompokkan (mis. LAYANAN & OPERASIONAL / PENCATATAN & REKAM DATA / PENGATURAN & KELOLA), "Mode Fokus" (sembunyikan sidebar), footer versi.
- Konten: header (judul, deskripsi, tombol aksi), kartu KPI, filter, tabel (sortir, Pratinjau PDF, CSV, paginasi).

## Katalog modul (kategori → modul: submenu)
- **Pelayanan**: RME (Daftar Pasien; Berkas Lengkap; ICD-10 Diagnosis; ICD-9 Tindakan; Resume Medis; Peminjaman Berkas; Audit KLPCM; Pelepasan Informasi) · Pendaftaran (Master Pasien; Registrasi Kunjungan; Antrian; Riwayat Pendaftaran; Check-in Online) · IGD · Poliklinik · Rawat Inap · Operasi · Laboratorium & LIS · Radiologi & PACS · ICU · Rehabilitasi Medik · Gizi · Telemedicine · Portal Pasien.
- **Manajemen**: SDM & Shift · Inventory · Mutu & Safety · Multi-Branch · CRM.
- **Farmasi**: Apotek Ralan · Apotek Ranap · Stok Obat (Fornas/KFA, Narkotika & LASA).
- **Keuangan**: Kasir · BPJS Klaim (INA-CBGs, Vedika) · Laporan.
- **Bridging**: Hub · WA Gateway · Anjungan · API · JKN Mobile · VClaim · Vedika · Orthanc · BPJS E-MR · HFIS · Veronisa · SatuSehat · Sertisign · Cloudflare.
- **Sistem**: Blueprint · Pengaturan Klinik · Panduan · Notifikasi · Profile · Security (Users, Roles, Sesi, 2FA) · Audit Trail · Backup & DR · Monitoring.

## Pendaftaran
- Header + aksi: Peta Faskes & Rujukan, **+ Pasien Baru (Wizard)**, Daftar Kunjungan Cepat; KPI; strip 5 sub-modul.
- Master Pasien: tabel (No. RM, NIK, Nama, L/P, Tgl Lahir, HP, Penjamin, aksi Daftar Kunjungan / Cetak Kartu).
- Wizard 8 langkah: Demografi · Kontak & Alamat (wilayah berjenjang, kontak darurat) · Pekerjaan · Penjamin (cek BPJS V-Claim) · Dokumen · Rujukan · Data Medis (alergi) · Persetujuan (TTD).
- Registrasi Kunjungan: sub-tab Rawat Jalan/IGD/Rawat Inap; isian pasien, poli, dokter DPJP, penjamin, tipe kunjungan, keluhan.

## RME
- Halaman modul = Daftar Pasien (tabel + aksi Buka RME).
- **Buka RME = overlay layar penuh**: header pasien (No. RM, umur, **alergi**, kunjungan, DPJP), pilih peran tampilan, menu kiri berkelompok:
  - Berkas Lengkap (Dossier) · Administrasi & Legalitas (ringkasan masuk/keluar, persetujuan ranap, hak pasien) · Penilaian & Asuhan (Asesmen Awal Medis, Asesmen Awal Keperawatan [Morse, NRS, MST], CPPT, Problem List & ICD-10, Alergi) · Tindakan & Persetujuan (Informed Consent, Lap. Operasi, Lap. Anestesi) · Grafik & Pemantauan (TTV, CPO/Kardeks, kurva tumbuh, imunisasi) · Penunjang & Ringkasan (lab, radiologi, Resume Medis).
  - Default: ringkasan Active Problems, Active Medications, Allergies, Latest Vitals.
- CPPT: daftar kunjungan → detail kunjungan dengan tab Catatan SOAP · Pemeriksaan Fisik · Triase & TTV · Resep & Order · Addendum; tombol TTE.

## Sengaja TIDAK ditiru
- Kartu peran / "isi cepat" yang mengisi kredensial staf atau pasien, tombol Auto-Fill Dummy (melanggar aturan tanpa akun seed).
- NIK tampil utuh di tabel (aturan baru: masking).
- Angka KPI/insight statis (tanpa mock sukses palsu): KPI hanya bila ada endpoint nyata.
- Fitur di luar PRD §4/§7 (mode Klinik/RS, SSO Google, AI Copilot, dsb.) butuh persetujuan owner.
