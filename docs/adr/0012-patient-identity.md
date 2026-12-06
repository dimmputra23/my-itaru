# ADR-0012: Identitas pasien (No. RM dan NIK)

- Status: Diterima · 2026-12-06 · owner
- Terkait: ADR-0005 (lokasi PHI), PRD §7 domain 02

## Konteks
Domain 02 dimulai dari `patients` dan `encounters` (PRD §7). Dua hal perlu keputusan sebelum skema ditulis: format No. RM dan cara menyimpan NIK. NIK adalah identitas nasional; bocornya dump database tidak boleh membuka NIK seluruh pasien (UU PDP).

## Keputusan

### No. RM
- 8 digit dari sequence database (`00000001`, `00000002`, ...). Tidak pernah dipakai ulang, juga untuk pasien yang digabung atau dinonaktifkan.
- Cetakan boleh diberi pemisah (`00-00-00-01`), tapi yang disimpan dan dicari tetap 8 digit.

### NIK
- Disimpan terenkripsi AES-256-GCM: `nik_ciphertext = 0x01 ‖ nonce(12) ‖ ciphertext+tag`, AAD `patients.nik`. Byte pertama adalah versi kunci untuk rotasi.
- Pencarian dan keunikan memakai blind index `nik_blind_index = HMAC-SHA256(PHI_BLIND_INDEX_KEY, nik)`, unik di database.
- Kunci dari env, base64 32 byte: `PHI_ENCRYPTION_KEY` dan `PHI_BLIND_INDEX_KEY` (dua kunci berbeda). Tanpa nilai bawaan. Operasi yang butuh NIK gagal tertutup bila kunci kosong; saat endpoint pasien dibuat, kunci menjadi wajib saat start.
- NIK harus 16 digit. NIK boleh kosong (bayi baru lahir, WNA, pasien tanpa identitas di IGD).
- NIK tidak pernah masuk log, audit `details`, atau pesan error.

### Kolom lain
Nama, tanggal lahir, jenis kelamin (`male`/`female`/`other`/`unknown`, selaras FHIR), telepon, alamat + `region_code` (master wilayah ADR-0010-c). Disimpan biasa, dilindungi enkripsi disk (ADR-0005) dan RBAC.

### Kunjungan (`encounters`)
Kelas dan status memakai kode FHIR (SATUSEHAT): kelas `AMB` (rawat jalan), `EMER` (IGD), `IMP` (rawat inap); status `planned`, `arrived`, `in-progress`, `finished`, `cancelled`. Penjamin sementara `umum` / `bpjs` / `asuransi`; detail penjamin menunggu ADR kelompok antrean/poli/penjamin.

## Alternatif yang ditolak
- **No. RM tahun + urut.** Lebih panjang dan perlu penanganan pergantian tahun.
- **NIK teks biasa.** Siapa pun yang memegang dump database bisa membaca seluruh NIK.
- **Hash NIK tanpa kunci.** NIK hanya 16 digit dengan struktur dikenal; hash biasa bisa ditebak habis (brute force).

## Konsekuensi
- Kehilangan `PHI_ENCRYPTION_KEY` berarti NIK tidak bisa dibaca lagi. Kunci wajib ikut backup rahasia terpisah dari backup database.
- Pencarian NIK hanya cocok persis (tidak bisa sebagian).
- Rotasi kunci: tambah versi baru, enkripsi ulang bertahap; blind index perlu dihitung ulang bila kuncinya diganti.
