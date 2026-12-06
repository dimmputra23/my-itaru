# ADR-0017: SDM — pegawai, jadwal, presensi, cuti (domain 04)

- Status: Diusulkan · 2026-12-06 · menunggu owner
- Terkait: PRD §4.3 EMP-02/03/04, §7 domain 04, ADR-0008 (Kepala Unit hanya unitnya), ADR-0010 (hierarki unit, lampiran file), ADR-0016 (staf tanpa NIK)

## Konteks

PRD §7 domain 04 menyebut `employees`, `doctor_schedules`, `shift_rosters`, `attendance_logs`, `leave_requests`. EMP-02 minta tukar shift dengan persetujuan kepala unit; EMP-03 minta cuti berjenjang; EMP-04 minta direktori dan pemantauan STR/SIP. Aplikasi lama hanya punya data statis (`dataPegawai.ts`, `dataDokter.ts`), tanpa alur persetujuan. Izin `hr.shift_swap.approve` dan `hr.leave.approve` sudah ada di peran `kepala_unit`.

## Keputusan

1. **`employees`**: data kepegawaian, terpisah dari akun login. `staff_user_id` opsional dan unik (pegawai tanpa akun boleh ada). Kolom: nomor pegawai unik, nama, `unit` (kode `^[a-z0-9_]+$`), jabatan, profesi (`medis`, `keperawatan`, `kebidanan`, `farmasi`, `penunjang`, `non_medis`), status aktif, tanggal masuk, kontak kerja, nomor + masa berlaku STR dan SIP. **Tanpa NIK** pegawai (tidak diminta PRD).
2. **Unit = kode teks** di `employees.unit` dan `shift_rosters.unit`. Tabel hierarki unit (gap ADR-0010) menyusul; lingkup Kepala Unit = pegawai dengan `unit` sama dengan unit pegawai milik approver.
3. **`doctor_schedules`**: jadwal praktik mingguan per dokter per poli (hari ISO 1–7, jam mulai < jam selesai, kuota opsional, berlaku dari/sampai). Jadwal satu dokter di hari sama tidak boleh tumpang tindih (dicek di API).
4. **`shift_rosters`**: satu baris per pegawai per tanggal per shift (`pagi`, `siang`, `malam`), unik.
5. **`shift_swap_requests`** (di luar §7; dicatat di ADR ini sesuai aturan ADR-0010): EMP-02 butuh jejak pengajuan. Alur `pending_peer` → rekan setuju → `pending_approval` → Kepala Unit unitnya → `approved` (pegawai kedua baris roster ditukar dalam transaksi yang sama) atau `rejected`; pengaju bisa `cancelled` selama belum diputus. Satu baris roster hanya boleh ada di satu pengajuan terbuka (partial unique index). Kedua roster harus satu unit.
6. **`attendance_logs`**: satu baris per pegawai per tanggal kerja; `clock_in_at`, `clock_out_at` (sekali, harus setelah masuk). Tanggal kerja dihitung server dengan zona `FACILITY_TIMEZONE` (default `Asia/Jakarta`), bukan dari klien. Tanpa geolokasi/foto (tidak diminta PRD).
7. **`leave_requests`**: jenis `tahunan`, `sakit`, `izin`; rentang tanggal; alasan. Berjenjang: `pending` → Kepala Unit (`hr.leave.approve`, unit sama) → `unit_approved` → SDM (`hr.employee.manage`) → `approved`; tiap tingkat bisa `rejected`; pengaju bisa `cancelled` sebelum `approved`. Pengajuan tumpang tindih dengan cuti terbuka/disetujui ditolak. **Lampiran dokumen menyusul** setelah tabel lampiran file (gap ADR-0010) ada.
8. **Izin baru** `hr.employee.manage` untuk `super_admin` (kelola pegawai, jadwal dokter, roster, rekap, STR/SIP, persetujuan tingkat 2). Aksi diri (presensi, cuti, tukar shift, lihat roster sendiri) cukup akun staf yang tertaut ke pegawai. Direktori dan jadwal dokter bisa dibaca semua staf terautentikasi; roster unit bisa dibaca pegawai unit itu (untuk memilih rekan tukar shift).
9. **Zero-PHI**: audit hanya id dan status; alasan cuti, nomor STR/SIP, dan kontak tidak masuk audit details atau log.

## Konsekuensi

- Rekap kehadiran bulanan dan daftar STR/SIP kedaluwarsa tersedia dari data nyata, tanpa angka statis.
- Eskalasi WhatsApp untuk persetujuan tertunda (EMP-05) menyusul bersama WA Gateway.
- Bila hierarki unit nanti ada, kolom `unit` dimigrasikan ke FK.
