# MYITARU

SIMK/SIMRS polyglot (TypeScript/React, Python FastAPI, Rust Axum, Laravel WA Gateway, PostgreSQL). Spesifikasi induk: PRD v4.1.0 (`docs/prd.md` bila sudah disalin). Bahasa UI: Bahasa Indonesia; istilah medis standar (RME, SEP, VClaim, KLPCM, CPPT, SOAP, Fornas, KFA, LASA) dipertahankan.

## Aturan proyek
- Tanpa mock sukses palsu: integrasi tanpa kredensial (SATUSEHAT, BPJS) membalas 503 "belum dikonfigurasi". Kredensial hanya lewat env, kosong di `.env.example`.
- Zero-PHI logging: No. RM, NIK, nama pasien, diagnosis tidak boleh masuk log.
- Tanpa fitur di luar PRD Bagian 4 & 7 tanpa persetujuan owner.
- Detail per paket ada di `<paket>/CLAUDE.md` + `<paket>/CODEMAP.md`.

## Token Discipline (WAJIB, target −90% per tugas; detail `docs/token-discipline.md` §7)
Berlaku otomatis di SETIAP sesi baru sejak turn pertama, tanpa perlu diingatkan owner.

### Sesi & turn (tuas terbesar: biaya = ukuran konteks × jumlah turn)
- Satu domain/PR = satu sesi. Setelah PR dibuka atau di-merge: perbarui `.claude/state.md`, lalu minta owner mulai sesi baru. Jangan lanjut domain berikutnya di sesi yang sama sampai auto-compact.
- Target ≤40 turn per domain. Gabungkan langkah: satu panggilan Bash berisi beberapa perintah read-only; satu script (python/sed/heredoc) untuk banyak edit mekanis; panggilan independen paralel dalam satu pesan.
- Tulis file baru utuh sekali jadi; jangan pecah jadi banyak Edit kecil. Jangan Read ulang file yang baru ditulis/diedit.
- Verifikasi E2E/API lewat SATU script yang mencetak `PASS/FAIL` per langkah, bukan puluhan panggilan curl/browser terpisah.
- Browser: `get_page_text`/`find` dulu; screenshot hanya untuk bukti visual akhir, `scale` ≤0.5, maksimal 2 per tugas.
- Test: jalankan file terdampak saja; seluruh suite hanya sekali sebelum commit.
- Subagent/workflow dilarang kecuali owner memintanya.
- Pesan status ke owner ≤1 baris; balasan akhir ≤15 baris.

### Membaca & mencari
- Cari dulu, baru baca: Grep output_mode=files_with_matches + head_limit 30, selalu dengan path/glob/type. Jangan grep root monorepo tanpa filter.
- Lalu Grep content -n -C 3 hanya di 1-3 file relevan.
- File kode >300 baris: `node scripts/outline.mjs <file>`, lalu Read offset/limit ≤200 baris di sekitar simbol. Jangan Read utuh.
- Cek `docs/CODEMAP.md` / `<paket>/CODEMAP.md` sebelum mencari helper/komponen yang mungkin sudah ada.
- Markdown >200 baris: Grep '^#' -n, baca hanya section yang perlu.
- Jangan Read ulang file yang baru diedit; hasil Edit sudah otoritatif.
- Jangan buka lockfile, dist/, build/, target/, vendor/, node_modules/, *.min.*, snapshot, migration lama kecuali diminta. Dependensi: `npm ls <pkg> --depth=0`, `composer show <pkg>`, `cargo tree -i <crate> --depth 1`, `pip show <pkg>`.
- JSON/API besar: filter dengan jq/`node -e`, cetak field yang perlu saja. `gh` pakai --json + --limit.
- Butuh menghitung/menyaring >20 baris data: tulis one-liner yang mencetak JAWABAN saja.

### Perintah shell
- Test/build/lint/install: `bash scripts/q.sh <cmd>` (hook membungkus otomatis). Log penuh: `.claude/tmp/last.log`.
- Jalankan test paket/file terdampak saja, bukan seluruh suite.
- git: `git status -sb`, `git log --oneline -n 20`, `git diff --stat` lalu `git diff -U1 -- <file>`, `git commit -q`.
- Flag ringkas: `pytest -q --tb=short -x`, `vitest run --reporter=dot`, `cargo test -q`, `tsc --noEmit --pretty false`, `ruff check --output-format concise`, `php artisan test --compact`.
- Perintah yang bisa mencetak tanpa batas wajib `| head -n 80` / `| tail -n 80`.
- Gabungkan perintah read-only terkait dalam satu panggilan; panggilan independen paralel dalam satu pesan.

### Menulis kode (minimal change)
- Urutan: tidak perlu? lewati → reuse helper repo → stdlib → dependensi terpasang → kode minimal. Jangan tambah dependensi untuk beberapa baris.
- Tanpa abstraksi, opsi, atau kode "untuk nanti" yang tidak diminta.
- Edit kecil via Edit; jangan Write ulang file yang ada kecuali >50% berubah.
- Kontrak API: OpenAPI di `contracts/` adalah sumber kebenaran; jangan baca controller lintas bahasa untuk tahu bentuk payload.
- Jangan pernah memangkas: validasi di trust boundary, error handling, keamanan, permintaan owner.

### Subagent & skill
- Subagent hanya untuk eksplorasi luas (>3 pencarian lintas paket). Wajib kembalikan ≤15 baris temuan file:line. Maksimal 2 paralel kecuali diminta.
- Skill hanya jika owner menyebutnya atau tugas jelas cocok. Jangan muat skill proses/meta untuk edit kecil.

### Balasan
- Laporan/balasan ke owner WAJIB gaya caveman (skill `caveman`): jawaban dulu, kalimat pendek, tanpa filler; fakta teknis utuh.
- Tanpa pembuka, tanpa mengulang tugas, tanpa ringkasan penutup panjang. Jangan echo kode/output yang sudah ada; rujuk path:line.
- Tutup dengan ≤2 baris: apa yang belum diverifikasi / risiko. Kode, path, perintah, error tetap verbatim.

### Alat hemat token (terpasang global)
- RTK: hook otomatis meringkas output shell; `rtk bypass <cmd>` hanya bila output rusak.
- Serena MCP: navigasi/edit berbasis simbol LSP; utamakan dibanding Read file utuh.
- Ponytail: perubahan terkecil yang menyelesaikan tugas (YAGNI).
- Headroom: sesi CLI terminal lewat `headroom wrap claude` (sesi Desktop tidak lewat proxy).

### State
- Pertahankan `.claude/state.md` ≤2 KB: tujuan, keputusan, file disentuh, langkah berikut. Perbarui tiap subtugas selesai.

## Gotchas
- (tambahkan koreksi 1 baris setiap ada kesalahan berulang)
- uv memilih Python LibreOffice → `uv tool install`/`uv python` pakai `--managed-python`.
- `scripts/q.sh npx ...` salah resolve path; web-core pakai `npm run -s typecheck` / `npm run -s test -- <file>`.
- Fixture `test_icu.new_encounter` satu pasien per test; rawat jalan (AMB) wajib poli → pakai `EMER`/`IMP`.
- FastAPI `Query` default lewat `Annotated[...]` (ruff B008); f-string SQL konstan beri `# noqa: S608 - konstan`.
- Sesi Desktop tidak lewat proxy Headroom; untuk hemat via proxy jalankan CLI `headroom wrap claude`.
- super_admin tidak punya `patient.register`; E2E/uji alur pasien pakai akun `pendaftaran_rm` terpisah (override ke diri sendiri ditolak).
- web-core: `npx vite` dari `apps/web-core` salah resolve; pakai `node node_modules/vite/bin/vite.js preview`.
