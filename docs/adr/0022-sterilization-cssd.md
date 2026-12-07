# ADR-0022: CSSD — master set instrumen, siklus sterilisasi, distribusi steril (domain 09)

- Status: Diusulkan · 2026-12-06 · menunggu owner
- Terkait: PRD §4.4 butir 9 (CSSD), §5 (role Petugas CSSD), §7 domain 09, ADR-0020 (booking OK)

## Konteks

PRD §7 domain 09 menyebut `instrument_sets`, `sterilization_cycles`, `cssd_distributions`; §4.4 butir 9 meminta pelacakan siklus sterilisasi, pengemasan, dan distribusi instrumen bedah steril. Izin `cssd.cycle.write` dan `cssd.distribution.write` sudah di-seed untuk role `cssd` (migrasi `4ac394675d6b`), jadi tidak ada izin/grant baru: role Petugas CSSD (PRD §5) adalah pelaku seluruh alur.

## Keputusan

1. **`instrument_sets`**: master set yang dipakai ulang; satu kode (`^[A-Z0-9][A-Z0-9-]{1,31}$`, unik) = satu set fisik, kategori tetap, jumlah instrumen 1–500, aktif/nonaktif (tidak dihapus). Dikelola `cssd.cycle.write` (petugas yang mengemas set paling tahu isi set); set dalam siklus terbuka tidak bisa dinonaktifkan.
2. **`sterilization_cycles` = satu kemasan set yang diproses** (bukan satu muatan mesin; muatan dicatat sebagai `sterilizer_code` + `load_no`). Status `packed → sterilizing → sterile | failed`, lalu `distributed → returned`. Satu siklus terbuka per set (indeks unik parsial). Metode uap/EtO/plasma/panas kering. **Rilis steril wajib indikator kimia lulus dan indikator biologis tidak gagal** (boleh n/a); dijaga CHECK DB. Kedaluwarsa = waktu selesai + masa simpan (1–365 hari, bawaan 30). Kemasan kedaluwarsa tidak bisa didistribusi; saat set dikemas ulang siklus lama ditutup `expired` di transaksi sama. Waktu tiap langkah tidak boleh di masa depan atau mendahului langkah sebelumnya.
3. **`cssd_distributions`**: satu distribusi per siklus (unik). Unit tujuan berformat kode unit (`^[a-z0-9_]{1,32}$`). **Keterkaitan OK**: `surgery_booking_id` opsional; booking harus masih terbuka (bukan selesai/batal) dan unit tujuan bawaan = `room_code` booking. Pengembalian set kotor menutup siklus (`returned`) sehingga set siap dikemas ulang. Ditulis `cssd.distribution.write`.
4. Baca: izin CSSD atau `ok.schedule.manage` (perawat OK perlu melihat set yang siap/berada di kamar). Data non-PHI; tampilan booking hanya jadwal, tanpa identitas pasien. Audit hanya id (+ `passed` untuk hasil siklus, daftar field untuk ubah set).

## Konsekuensi

- Tidak ada pelacakan per instrumen di dalam set, log suhu/tekanan mesin, atau stok bahan kemas (di luar PRD).
- Booking OK tidak menolak dimulai bila set belum didistribusikan; integrasi ketat menunggu keputusan owner.
- Petugas OK belum bisa mencatat penerimaan/pengembalian sendiri; perlu grant `cssd.distribution.write` bila owner menghendaki.
