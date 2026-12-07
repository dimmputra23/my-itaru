# ADR-0025: Patient Relations (CRM) — keluhan, survei kepuasan, tindak lanjut (domain 12)

- Status: Diusulkan · 2026-12-07 · menunggu owner
- Terkait: PRD §7 domain 12, §4 butir 15 ("CRM dan penanganan keluhan pasien"), PAT-05 (Pengaduan Layanan, Rating Kesan), ADR-0013 (Staff)

## Konteks

PRD §7 domain 12 menyebut `patient_complaints`, `satisfaction_surveys`, `crm_followups`. Seed `4ac394675d6b` tidak punya izin `crm.*`. Sisi pasien (pengaduan & rating dari aplikasi pasien) baru ada di domain 13 Patient Portal; pengiriman WA lewat domain 17.

## Keputusan

1. **Izin baru `crm.manage`** untuk `pendaftaran_rm` (front office/humas) dan `kepala_unit`. Baca: `crm.manage` atau `dashboard.executive.read` (direksi).
2. **`patient_complaints`**: kanal (`langsung`, `telepon`, `whatsapp`, `email`, `kotak_saran`, `portal`), kategori (`pelayanan_medis`, `keperawatan`, `administrasi`, `fasilitas`, `biaya`, `farmasi`, `lainnya`), tingkat (`rendah`, `sedang`, `tinggi`). Pasien opsional (pengunjung/anonim); bila kunjungan diisi, pasien diambil dari kunjungan dan harus cocok. Status `open → in_progress → resolved → closed` (`open → resolved` boleh); `resolved` wajib uraian penyelesaian; `closed` ditolak bila masih ada tindak lanjut `planned`. CHECK DB menjaga kelengkapan per status.
3. **`crm_followups`**: tertaut ke tepat satu keluhan (tujuan `keluhan`) atau satu kunjungan (`pasca_rawat`, `kontrol`, `lainnya`) — CHECK DB. Pasien diturunkan dari induknya. Metode `telepon`, `whatsapp`, `kunjungan`, `email`; jatuh tempo tanggal. `planned → done` (hasil `tercapai`/`tidak_tercapai`) atau `planned → cancelled` (alasan wajib). Keluhan `closed` menolak tindak lanjut baru.
4. **`satisfaction_surveys`** (append-only, trigger): satu per kunjungan (unik), hanya kunjungan `finished`. Skor umum 1–5, NPS 0–10 opsional, komentar, kanal (`petugas`, `kiosk`, `whatsapp`, `portal`). Ringkasan (`/crm/summary`) dihitung server: jumlah, rata-rata skor, NPS (% promotor 9–10 − % detraktor 0–6), jumlah keluhan per status dalam rentang tanggal (default 30 hari, zona faskes).
5. Zero-PHI: audit hanya id; uraian keluhan, penyelesaian, catatan tindak lanjut, komentar, dan skor tidak diaudit.

## Konsekuensi

- Tidak ada SLA/eskalasi otomatis, penugasan ke unit, lampiran, atau kirim WA otomatis (di luar PRD §7 / menunggu domain 13 & 17).
- Survei dari portal pasien memakai endpoint yang sama setelah domain 13 (aktor pasien) ada.
