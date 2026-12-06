# ADR-0019: Intensive Care (ICU) — admisi, flowsheet vital, ventilator, balance cairan (domain 06)

- Status: Diusulkan · 2026-12-06 · menunggu owner
- Terkait: PRD §4.4 butir 9 (ICU: pemantauan intensif hemodinamik dan alat bantu napas), §5 (Perawat: Tanda Vital, Balance Cairan), §7 domain 06, ADR-0014 (catatan klinis tidak diubah diam-diam), ADR-0017 (zona waktu faskes)

## Konteks

PRD §7 domain 06 menyebut `icu_admissions`, `icu_vital_flows`, `ventilator_logs`, `icu_fluid_balances`. Izin `vitals.write` dan `fluid_balance.write` sudah ada di peran Perawat/Bidan. Form dossier `fluid_balance` (ADR-0015) adalah ringkasan per periode di kunjungan biasa; ICU butuh pencatatan per jam yang bisa dijumlah server.

## Keputusan

1. **`icu_admissions`**: satu episode ICU dalam kunjungan rawat inap (`IMP`) yang masih aktif. Kode bed teks `^[A-Za-z0-9_.-]{1,16}$`, asal (`igd`, `ok`, `ranap`, `rujukan`, `lainnya`). Paling banyak satu episode aktif per kunjungan dan satu pasien aktif per bed (partial unique). Pulang ICU mencatat waktu, petugas, dan disposisi (`ranap`, `pulang`, `rujuk`, `meninggal`, `aps`). Izin baru `icu.admission.manage` untuk Dokter dan Perawat/Bidan.
2. **Flowsheet append-only**: `icu_vital_flows`, `ventilator_logs`, `icu_fluid_balances` ditolak UPDATE/DELETE/TRUNCATE oleh trigger. Koreksi = baris baru dengan `supersedes_id` (unik, episode sama); `is_void` menarik baris lama tanpa pengganti. Tampilan hanya baris yang tidak digantikan dan bukan void. Riwayat lengkap tetap ada.
3. **Vital** (`vitals.write`): HR, TD sistolik/diastolik, RR, suhu, SpO2, GCS E/V/M (lengkap atau kosong), CVP, skor nyeri. Minimal satu nilai. MAP dan total GCS dihitung saat baca, tidak disimpan.
4. **Ventilator** (izin baru `icu.ventilator.write`, Dokter dan Perawat/Bidan): mode (`vc_ac`, `pc_ac`, `simv`, `psv`, `cpap`, `bipap`, `hfnc`, `lainnya`), FiO2 21–100, PEEP, volume tidal, laju set, pressure support, tekanan puncak, aliran (HFNC).
5. **Balance cairan** (`fluid_balance.write`): entri masuk/keluar per rute dengan volume mL. Rekap server per **hari cairan 07:00–07:00** zona `FACILITY_TIMEZONE`, dibagi shift Pagi 07–14, Siang 14–21, Malam 21–07, plus total per rute. IWL dicatat sebagai entri keluar rute `iwl` (tidak dihitung otomatis).
6. **Waktu observasi**: tidak sebelum waktu admisi ICU dan tidak lebih dari 5 menit ke depan. Penulisan hanya untuk episode aktif dalam kunjungan aktif.
7. **Zero-PHI**: audit hanya id episode/baris, jenis, dan jumlah. Nilai klinis, bed, dan disposisi tidak masuk audit details atau log.

## Konsekuensi

- Rekam jejak flowsheet bisa direkonstruksi dan tidak bisa diubah.
- Skor ICU (APACHE/SOFA) dan EWS tidak dibuat karena tidak disebut PRD.
- Integrasi monitor/ventilator (hardware bridge) menyusul di domain 16.
