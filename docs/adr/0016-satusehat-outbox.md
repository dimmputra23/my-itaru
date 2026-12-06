# ADR-0016: Antrean SATUSEHAT (domain 03)

- Status: Diusulkan · 2026-12-07 · menunggu owner
- Terkait: PRD §6 (SATUSEHAT offline), §7 domain 03, ADR-0005 (lokasi PHI), ADR-0010 (alias `satusehat_outbox` = `fhir_sync_queue`), ADR-0012 (identitas pasien)

## Konteks

PRD §6 minta Encounter/Condition dikirim asinkron setelah kunjungan selesai, disimpan di antrean lokal saat internet putus, lalu dikirim ulang dengan *exponential backoff*. Kredensial SATUSEHAT belum ada. Aplikasi lama hanya punya proxy langsung (`satuSehat.ts`) tanpa outbox.

## Keputusan

1. **Tabel domain 03** (PRD §7):
   - `ihs_patient_mappings` (pasien → IHS Number) dan `ihs_practitioner_mappings` (staf → IHS Number Practitioner), satu baris per pasien/staf, IHS unik.
   - `fhir_sync_queue`: satu baris per resource lokal (`Encounter` per kunjungan, `Condition` per diagnosis), unik (`resource_type`, `local_id`). Status `pending` → `sent`, atau `dead` setelah batas percobaan; `dead` bisa dikembalikan ke `pending` oleh admin.
   - `fhir_transaction_logs`: catatan tiap percobaan (status HTTP, hasil, kode galat). Append-only lewat trigger.
2. **Antrean menyimpan referensi, bukan payload.** Payload FHIR dibangun dari tabel klinis saat dikirim. Alasannya: tidak menggandakan PHI (nama, NIK) ke tabel lain, dan koreksi data sebelum terkirim ikut terbawa. Ini berbeda dari catatan legacy-gap-analysis §7.4 (payload disimpan); keputusan ini menggantikannya.
3. **Enqueue otomatis** saat kunjungan berstatus `finished`, dalam transaksi yang sama: 1 Encounter + 1 Condition per diagnosis. Kunjungan batal tidak dikirim. Antrean tetap terisi walau kredensial kosong; status integrasi menampilkan "menunggu kredensial".
4. **Prasyarat kirim** diperiksa saat kirim, bukan saat enqueue: mapping IHS pasien, mapping Practitioner DPJP, dan Location poli. Bila belum ada, baris tetap `pending` dengan `last_error_code` (`MAPPING_PATIENT_MISSING`, `MAPPING_PRACTITIONER_MISSING`, `LOCATION_MISSING`) dan dijadwalkan ulang. Condition menunggu Encounter-nya `sent` (butuh id FHIR Encounter).
5. **Location** disimpan sebagai kolom `clinics.satusehat_location_id` (nullable). Ini kolom tambahan di master poli (ADR-0010-c), bukan tabel baru.
6. **Worker** `python -m core_api.satusehat_worker [--once]`:
   - Kredensial kosong → tidak mengirim apa pun, keluar dengan pesan "belum dikonfigurasi". Tanpa mock.
   - Ambil baris jatuh tempo dengan `FOR UPDATE SKIP LOCKED`. Token OAuth2 di-cache sampai 30 detik sebelum kedaluwarsa.
   - Backoff `min(2^attempts menit, 6 jam)`; `dead` setelah 10 percobaan atau galat 4xx non-401/429 (payload ditolak, perlu perbaikan data).
   - Basis URL dari `SATUSEHAT_ENV` (staging/production).
7. **Lookup IHS pasien** `POST /api/v1/patients/{id}/ihs-lookup` memakai NIK terdekripsi ke `Patient?identifier=nik|...`; 503 bila kredensial kosong; mapping disimpan hanya bila tepat satu hasil. **Practitioner** dan **Location** diisi manual oleh admin (nomor dari portal SATUSEHAT); staf tidak menyimpan NIK.
8. **Zero-PHI:** log, `last_error_code`, `fhir_transaction_logs`, dan audit hanya berisi id, kode, dan status HTTP. Isi respons upstream tidak disimpan.
9. Izin baru `integration.satusehat.manage` untuk `super_admin`.

## Konsekuensi

- Data klinis tetap jalan offline; pengiriman tertunda tanpa kehilangan.
- Observation/MedicationRequest menyusul setelah domain tanda vital dan resep ada.
- Belum diuji ke server Kemenkes; uji staging butuh kredensial owner (PRD §9.2.3).
