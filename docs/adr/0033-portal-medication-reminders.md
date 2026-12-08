# ADR-0033: Pengingat obat Portal melalui WhatsApp (B9)

- Status: Diusulkan · 2026-12-08 · menunggu owner
- Terkait: backlog B9, ADR-0026 (Patient Portal), ADR-0030 (WA Gateway), ADR-0018 (Farmasi)

## Konteks

Portal saat ini memiliki check-in pemulihan sisi staf, sedangkan ADR-0026 menunda sesi sisi
pasien. ADR-0030 menyediakan outbox WhatsApp idempoten dan gateway Laravel. Aturan pakai resep
berupa teks bebas, sehingga sistem tidak dapat menentukan waktu minum obat atau membuat jadwal
berulang dengan aman.

## Keputusan

1. Endpoint khusus staf dapat mengantrekan satu pengingat generik untuk kunjungan selesai yang
   memiliki setidaknya satu item resep yang telah diserahkan, pasien aktif, dan nomor WhatsApp.
2. Staf wajib mengonfirmasi secara eksplisit bahwa pasien menyetujui pengingat ini. Endpoint
   memakai izin yang ada (`nursing.care.write` atau `crm.manage`) dan kunci idempotensi.
3. Pesan tidak memuat identitas pasien, obat, dosis, diagnosis, atau detail kunjungan. Outbox
   menyimpan tujuan dan pesan generik untuk pengiriman; respons API, audit, dan log worker tidak
   menampilkan keduanya.
4. Tanpa `WA_GATEWAY_URL` atau `WA_GATEWAY_TOKEN`, endpoint membalas 503. Respons 202 hanya
   berarti pesan masuk antrean, bukan sudah terkirim; status pengiriman tetap ditentukan worker
   dan gateway yang ada.
5. Pengingat ini dipicu staf satu kali. Jadwal berulang dan persetujuan yang dikelola pasien
   ditunda sampai portal memiliki sesi sisi pasien dan jadwal obat terstruktur.

## Konsekuensi

- Tidak diperlukan migrasi database atau endpoint Laravel baru; portal memakai outbox ADR-0030
  dan jalur gateway `POST /api/v1/messages` yang ada.
- Konfirmasi persetujuan adalah pernyataan staf untuk setiap permintaan; sistem belum menyimpan
  pilihan ikut serta yang dikelola pasien.
- PRD v4.1.0 tidak tersedia di checkout ini, sehingga alur usulan ini perlu ditinjau owner
  terhadap kebutuhan resmi.
