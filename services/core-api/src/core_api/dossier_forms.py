"""Definisi 24 form Complete Clinical Dossier + validasi dan skor (ADR-0007, ADR-0015).

CPPT (form #6) tetap di `cppt_entries`. Skor dan rentang dihitung dari definisi di sini;
klien tidak pernah mengirim skor. Mengubah definisi = menaikkan `version`.
Pesan galat hanya memuat kode field, tidak pernah nilai isian.
"""

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Literal

FieldType = Literal[
    "text", "longtext", "bool", "int", "decimal", "date", "datetime", "time", "choice",
    "multichoice", "rows",
]  # fmt: skip
MAX_TEXT = 500
MAX_LONGTEXT = 20_000


class DossierError(ValueError):
    def __init__(self, field_code: str, reason: str) -> None:
        super().__init__(f"{field_code}: {reason}")
        self.field = field_code
        self.reason = reason


@dataclass(frozen=True)
class Opt:
    code: str
    label: str
    points: int | None = None


@dataclass(frozen=True)
class Fld:
    code: str
    label: str
    type: FieldType
    required: bool = False
    min: float | None = None
    max: float | None = None
    options: tuple[Opt, ...] = ()
    columns: tuple["Fld", ...] = ()
    max_rows: int = 100


@dataclass(frozen=True)
class Term:
    field: str
    column: str | None = None
    sign: int = 1
    optional: bool = False


@dataclass(frozen=True)
class Band:
    min: float
    code: str
    label: str


@dataclass(frozen=True)
class Score:
    terms: tuple[Term, ...] = ()
    bands: tuple[Band, ...] = ()
    unit: str = "poin"
    switch: str | None = None
    cases: tuple[tuple[str, tuple[Term, ...]], ...] = ()


@dataclass(frozen=True)
class Form:
    code: str
    title: str
    version: int
    write: tuple[str, ...]
    fields: tuple[Fld, ...]
    score: Score | None = None
    by_code: dict[str, Fld] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "by_code", {f.code: f for f in self.fields})


# ---------- pembentuk singkat ----------


def txt(code: str, label: str, req: bool = False) -> Fld:
    return Fld(code, label, "text", req)


def long(code: str, label: str, req: bool = False) -> Fld:
    return Fld(code, label, "longtext", req)


def yes(code: str, label: str, req: bool = False) -> Fld:
    return Fld(code, label, "bool", req)


def num(code: str, label: str, lo: float, hi: float, req: bool = False) -> Fld:
    return Fld(code, label, "int", req, lo, hi)


def dec(code: str, label: str, lo: float, hi: float, req: bool = False) -> Fld:
    return Fld(code, label, "decimal", req, lo, hi)


def when(code: str, label: str, req: bool = False) -> Fld:
    return Fld(code, label, "datetime", req)


def day(code: str, label: str, req: bool = False) -> Fld:
    return Fld(code, label, "date", req)


def pick(code: str, label: str, opts: str, req: bool = False) -> Fld:
    """`opts`: "kode=Label;kode=Label"."""
    options = tuple(Opt(*o.split("=", 1)) for o in opts.split(";"))
    return Fld(code, label, "choice", req, options=options)


def scored(code: str, label: str, *opts: tuple[str, str, int]) -> Fld:
    return Fld(code, label, "choice", True, options=tuple(Opt(c, lb, p) for c, lb, p in opts))


def rows(
    code: str, label: str, cols: tuple[Fld, ...], req: bool = False, max_rows: int = 100
) -> Fld:
    return Fld(code, label, "rows", req, columns=cols, max_rows=max_rows)


def total(*fields: str) -> tuple[Term, ...]:
    return tuple(Term(f) for f in fields)


HUBUNGAN = "pasien=Pasien sendiri;suami_istri=Suami/Istri;orang_tua=Orang tua;anak=Anak;saudara=Saudara kandung;wali=Wali lain"
KESADARAN = "compos_mentis=Compos mentis;apatis=Apatis;somnolen=Somnolen;sopor=Sopor;koma=Koma"
ANESTESI = "umum=Umum;regional=Regional;lokal=Lokal;sedasi=Sedasi"


def vitals() -> tuple[Fld, ...]:
    return (
        num("td_sistolik", "TD sistolik (mmHg)", 40, 300),
        num("td_diastolik", "TD diastolik (mmHg)", 20, 200),
        num("nadi", "Nadi (x/menit)", 20, 250),
        num("napas", "Napas (x/menit)", 4, 80),
        dec("suhu", "Suhu (°C)", 30, 45),
        num("spo2", "SpO2 (%)", 50, 100),
    )


def signer() -> tuple[Fld, ...]:
    return (
        txt("penanda_tangan_nama", "Nama penanda tangan", True),
        pick("hubungan", "Hubungan dengan pasien", HUBUNGAN, True),
        when("waktu_tanda_tangan", "Waktu tanda tangan", True),
        txt("saksi_nama", "Nama saksi"),
    )


def consent(extra: tuple[Fld, ...] = ()) -> tuple[Fld, ...]:
    return (
        txt("tindakan", "Tindakan yang diusulkan", True),
        long("dasar_diagnosis", "Diagnosis kerja dan dasar diagnosis", True),
        long("indikasi", "Indikasi", True),
        long("tata_cara", "Tata cara", True),
        long("tujuan", "Tujuan", True),
        long("risiko_komplikasi", "Risiko dan komplikasi", True),
        long("prognosis", "Prognosis", True),
        long("alternatif", "Alternatif dan risikonya", True),
        *extra,
        pick("keputusan", "Keputusan", "setuju=Setuju;menolak=Menolak", True),
        *signer(),
    )


def assessment(extra: tuple[Fld, ...]) -> tuple[Fld, ...]:
    return (
        *extra,
        long("keluhan_utama", "Keluhan utama", True),
        long("riwayat_penyakit_sekarang", "Riwayat penyakit sekarang", True),
        long("riwayat_penyakit_dahulu", "Riwayat penyakit dahulu"),
        long("riwayat_alergi", "Riwayat alergi (tulis 'tidak ada' bila tidak ada)", True),
        long("riwayat_obat", "Obat yang sedang dikonsumsi"),
        *vitals(),
        dec("berat_kg", "Berat badan (kg)", 0.3, 400),
        dec("tinggi_cm", "Tinggi badan (cm)", 20, 250),
        pick("kesadaran", "Kesadaran", KESADARAN, True),
        long("pemeriksaan_fisik", "Pemeriksaan fisik", True),
        long("status_psikososial", "Status psikososial dan spiritual"),
        long("rencana_asuhan", "Rencana asuhan", True),
    )


NYERI_BANDS = (
    Band(0, "tidak_nyeri", "Tidak nyeri"),
    Band(1, "ringan", "Nyeri ringan"),
    Band(4, "sedang", "Nyeri sedang"),
    Band(7, "berat", "Nyeri berat"),
)
FLACC = ("flacc_wajah", "flacc_kaki", "flacc_aktivitas", "flacc_menangis", "flacc_kenyamanan")


def _flacc(code: str, label: str, a: str, b: str, c: str) -> Fld:
    return Fld(code, label, "choice", options=(Opt("0", a, 0), Opt("1", b, 1), Opt("2", c, 2)))


_FORMS: tuple[Form, ...] = (
    Form(
        "general_consent",
        "General Consent",
        1,
        ("patient.register", "nursing.care.write"),
        (
            yes("persetujuan_perawatan", "Setuju menerima pelayanan dan perawatan", True),
            yes("hak_kewajiban_dijelaskan", "Hak dan kewajiban pasien telah dijelaskan", True),
            yes("pelepasan_informasi", "Setuju informasi medis dibuka kepada penjamin", True),
            long("privasi_permintaan", "Permintaan privasi"),
            long("nilai_kepercayaan", "Nilai dan kepercayaan yang perlu diperhatikan"),
            *signer(),
        ),
    ),
    Form(
        "informed_consent_tindakan", "Informed Consent Tindakan", 1, ("rme.soap.write",), consent()
    ),
    Form(
        "informed_consent_operasi",
        "Informed Consent Operasi",
        1,
        ("rme.soap.write",),
        consent(
            (
                pick("jenis_anestesi", "Rencana jenis anestesi", ANESTESI, True),
                day("rencana_tanggal", "Rencana tanggal operasi"),
                yes("kemungkinan_transfusi", "Kemungkinan transfusi darah"),
            )
        ),
    ),
    Form(
        "asesmen_awal_ranap",
        "Asesmen Awal Rawat Inap",
        1,
        ("rme.soap.write", "nursing.care.write"),
        assessment(
            (pick("asal_masuk", "Asal masuk", "igd=IGD;poli=Poliklinik;rujukan=Rujukan", True),)
        ),
    ),
    Form(
        "asesmen_awal_ralan_igd",
        "Asesmen Awal Rawat Jalan/IGD",
        1,
        ("rme.soap.write", "nursing.care.write", "triage.write"),
        assessment(
            (
                pick(
                    "cara_datang",
                    "Cara datang",
                    "sendiri=Datang sendiri;rujukan=Rujukan;ambulans=Ambulans",
                    True,
                ),
            )
        ),
    ),
    Form(
        "barthel_index",
        "Barthel Index",
        1,
        ("nursing.care.write", "rehab.program.write"),
        (
            scored(
                "bab",
                "Mengendalikan BAB",
                ("0", "Inkontinen", 0),
                ("5", "Kadang inkontinen", 5),
                ("10", "Kontinen", 10),
            ),
            scored(
                "bak",
                "Mengendalikan BAK",
                ("0", "Inkontinen/kateter", 0),
                ("5", "Kadang inkontinen", 5),
                ("10", "Kontinen", 10),
            ),
            scored(
                "perawatan_diri",
                "Membersihkan diri",
                ("0", "Butuh bantuan", 0),
                ("5", "Mandiri", 5),
            ),
            scored(
                "toilet",
                "Penggunaan toilet",
                ("0", "Tergantung", 0),
                ("5", "Butuh sebagian bantuan", 5),
                ("10", "Mandiri", 10),
            ),
            scored(
                "makan",
                "Makan",
                ("0", "Tidak mampu", 0),
                ("5", "Butuh bantuan", 5),
                ("10", "Mandiri", 10),
            ),
            scored(
                "berpindah",
                "Berpindah tempat tidur-kursi",
                ("0", "Tidak mampu", 0),
                ("5", "Bantuan besar", 5),
                ("10", "Bantuan kecil", 10),
                ("15", "Mandiri", 15),
            ),
            scored(
                "mobilitas",
                "Mobilitas",
                ("0", "Tidak mampu", 0),
                ("5", "Mandiri dengan kursi roda", 5),
                ("10", "Berjalan dengan bantuan", 10),
                ("15", "Mandiri", 15),
            ),
            scored(
                "berpakaian",
                "Berpakaian",
                ("0", "Tergantung", 0),
                ("5", "Butuh sebagian bantuan", 5),
                ("10", "Mandiri", 10),
            ),
            scored(
                "tangga",
                "Naik turun tangga",
                ("0", "Tidak mampu", 0),
                ("5", "Butuh bantuan", 5),
                ("10", "Mandiri", 10),
            ),
            scored("mandi", "Mandi", ("0", "Tergantung", 0), ("5", "Mandiri", 5)),
        ),
        Score(
            total(
                "bab",
                "bak",
                "perawatan_diri",
                "toilet",
                "makan",
                "berpindah",
                "mobilitas",
                "berpakaian",
                "tangga",
                "mandi",
            ),
            (
                Band(0, "total", "Ketergantungan total"),
                Band(21, "berat", "Ketergantungan berat"),
                Band(61, "sedang", "Ketergantungan sedang"),
                Band(91, "ringan", "Ketergantungan ringan"),
                Band(100, "mandiri", "Mandiri"),
            ),
        ),
    ),
    Form(
        "dnr",
        "Formulir DNR (Do Not Resuscitate)",
        1,
        ("rme.soap.write",),
        (
            long("alasan_klinis", "Alasan klinis", True),
            long("tindakan_tetap_diberikan", "Tindakan yang tetap diberikan"),
            txt("dokter_kedua_nama", "Dokter kedua yang memberi pendapat"),
            *signer(),
        ),
    ),
    Form(
        "discharge_planning",
        "Discharge Planning",
        1,
        ("nursing.care.write", "rme.soap.write"),
        (
            day("perkiraan_pulang", "Perkiraan tanggal pulang"),
            yes("usia_lanjut", "Usia lanjut (≥ 60 tahun)", True),
            yes("hambatan_mobilitas", "Hambatan mobilitas", True),
            yes("perawatan_lanjutan", "Butuh perawatan lanjutan di rumah", True),
            yes("bantuan_aktivitas", "Butuh bantuan aktivitas sehari-hari", True),
            long("edukasi", "Edukasi yang diberikan", True),
            long("alat_bantu", "Kebutuhan alat bantu"),
            long("rencana_kontrol", "Rencana kontrol", True),
            long("rujukan_lanjutan", "Rujukan lanjutan"),
            txt("pendamping", "Pendamping di rumah"),
        ),
    ),
    Form(
        "electrophysiology_exhibit",
        "Electrophysiology Exhibit",
        1,
        ("rme.soap.write", "nursing.care.write"),
        (
            pick(
                "jenis",
                "Jenis pemeriksaan",
                "ekg=EKG;eeg=EEG;emg=EMG;holter=Holter;lainnya=Lainnya",
                True,
            ),
            when("waktu_pemeriksaan", "Waktu pemeriksaan", True),
            txt("irama", "Irama"),
            num("laju_jantung", "Laju jantung (x/menit)", 10, 300),
            num("pr_ms", "Interval PR (ms)", 0, 1000),
            num("qrs_ms", "Durasi QRS (ms)", 0, 500),
            num("qtc_ms", "QTc (ms)", 0, 1000),
            txt("aksis", "Aksis"),
            long("temuan", "Temuan", True),
            long("kesimpulan", "Kesimpulan", True),
        ),
    ),
    Form(
        "risiko_jatuh_morse",
        "Risiko Jatuh Morse (dewasa)",
        1,
        ("nursing.care.write", "triage.write"),
        (
            scored(
                "riwayat_jatuh",
                "Riwayat jatuh (3 bulan terakhir)",
                ("tidak", "Tidak", 0),
                ("ya", "Ya", 25),
            ),
            scored(
                "diagnosis_sekunder",
                "Diagnosis sekunder (> 1 diagnosis)",
                ("tidak", "Tidak", 0),
                ("ya", "Ya", 15),
            ),
            scored(
                "alat_bantu",
                "Alat bantu jalan",
                ("tidak_ada", "Tidak ada/tirah baring/dibantu perawat", 0),
                ("kruk", "Kruk/tongkat/walker", 15),
                ("furnitur", "Berpegangan pada furnitur", 30),
            ),
            scored(
                "terapi_iv", "Terpasang infus/heparin lock", ("tidak", "Tidak", 0), ("ya", "Ya", 20)
            ),
            scored(
                "gaya_berjalan",
                "Gaya berjalan",
                ("normal", "Normal/tirah baring/kursi roda", 0),
                ("lemah", "Lemah", 10),
                ("terganggu", "Terganggu", 20),
            ),
            scored(
                "status_mental",
                "Status mental",
                ("sadar", "Sadar akan kemampuan diri", 0),
                ("lupa", "Lupa/tidak sadar keterbatasan", 15),
            ),
            long("intervensi", "Intervensi pencegahan"),
        ),
        Score(
            total(
                "riwayat_jatuh",
                "diagnosis_sekunder",
                "alat_bantu",
                "terapi_iv",
                "gaya_berjalan",
                "status_mental",
            ),
            (
                Band(0, "rendah", "Risiko rendah"),
                Band(25, "sedang", "Risiko sedang"),
                Band(45, "tinggi", "Risiko tinggi"),
            ),
        ),
    ),
    Form(
        "risiko_jatuh_humpty_dumpty",
        "Risiko Jatuh Humpty Dumpty (anak)",
        1,
        ("nursing.care.write", "triage.write"),
        (
            scored(
                "usia",
                "Usia",
                ("lt3", "< 3 tahun", 4),
                ("3_7", "3–7 tahun", 3),
                ("7_13", "7–13 tahun", 2),
                ("ge13", "≥ 13 tahun", 1),
            ),
            scored(
                "jenis_kelamin",
                "Jenis kelamin",
                ("laki", "Laki-laki", 2),
                ("perempuan", "Perempuan", 1),
            ),
            scored(
                "diagnosis",
                "Diagnosis",
                ("neurologi", "Kelainan neurologi", 4),
                ("oksigenasi", "Gangguan oksigenasi/dehidrasi/anemia/anoreksia/sinkop", 3),
                ("perilaku", "Gangguan perilaku/psikiatri", 2),
                ("lain", "Diagnosis lain", 1),
            ),
            scored(
                "kognitif",
                "Gangguan kognitif",
                ("tidak_sadar", "Tidak sadar keterbatasan", 3),
                ("lupa", "Lupa keterbatasan", 2),
                ("baik", "Orientasi baik", 1),
            ),
            scored(
                "lingkungan",
                "Faktor lingkungan",
                ("riwayat", "Riwayat jatuh/bayi di tempat tidur dewasa", 4),
                ("alat", "Memakai alat bantu/bayi di boks", 3),
                ("tempat_tidur", "Di tempat tidur", 2),
                ("rawat_jalan", "Area rawat jalan", 1),
            ),
            scored(
                "sedasi",
                "Respons pembedahan/sedasi/anestesi",
                ("lt24", "< 24 jam", 3),
                ("lt48", "< 48 jam", 2),
                ("gt48", "> 48 jam/tidak ada", 1),
            ),
            scored(
                "obat",
                "Penggunaan obat",
                ("banyak", "Beberapa obat sedatif/hipnotik/narkotik dll.", 3),
                ("satu", "Salah satu obat tersebut", 2),
                ("lain", "Obat lain/tidak ada", 1),
            ),
            long("intervensi", "Intervensi pencegahan"),
        ),
        Score(
            total("usia", "jenis_kelamin", "diagnosis", "kognitif", "lingkungan", "sedasi", "obat"),
            (Band(7, "rendah", "Risiko rendah"), Band(12, "tinggi", "Risiko tinggi")),
        ),
    ),
    Form(
        "fluid_balance",
        "Fluid Balance",
        1,
        ("fluid_balance.write",),
        (
            when("periode_mulai", "Awal periode", True),
            when("periode_selesai", "Akhir periode", True),
            dec("berat_kg", "Berat badan (kg)", 0.3, 400),
            rows(
                "intake",
                "Cairan masuk",
                (
                    Fld("waktu", "Jam", "time", True),
                    pick(
                        "sumber",
                        "Sumber",
                        "oral=Oral;ngt=NGT;infus=Infus;transfusi=Transfusi;lainnya=Lainnya",
                        True,
                    ),
                    num("volume_ml", "Volume (mL)", 0, 10_000, True),
                ),
                max_rows=200,
            ),
            rows(
                "output",
                "Cairan keluar",
                (
                    Fld("waktu", "Jam", "time", True),
                    pick(
                        "sumber",
                        "Sumber",
                        "urin=Urin;muntah=Muntah;drain=Drain;ngt=NGT;feses=Feses;perdarahan=Perdarahan;lainnya=Lainnya",
                        True,
                    ),
                    num("volume_ml", "Volume (mL)", 0, 10_000, True),
                ),
                max_rows=200,
            ),
            num("iwl_ml", "Insensible water loss (mL)", 0, 5_000),
        ),
        Score(
            (
                Term("intake", "volume_ml"),
                Term("output", "volume_ml", -1),
                Term("iwl_ml", sign=-1, optional=True),
            ),
            unit="mL",
        ),
    ),
    Form(
        "laporan_operasi",
        "Laporan Operasi",
        1,
        ("rme.soap.write",),
        (
            long("diagnosis_pra_bedah", "Diagnosis pra-bedah", True),
            long("diagnosis_pasca_bedah", "Diagnosis pasca-bedah", True),
            txt("jenis_operasi", "Jenis operasi", True),
            pick(
                "klasifikasi_luka",
                "Klasifikasi luka",
                "bersih=Bersih;bersih_terkontaminasi=Bersih terkontaminasi;terkontaminasi=Terkontaminasi;kotor=Kotor",
            ),
            pick("jenis_anestesi", "Jenis anestesi", ANESTESI, True),
            txt("operator_nama", "Operator", True),
            txt("asisten_nama", "Asisten"),
            txt("anestesi_nama", "Dokter anestesi"),
            when("mulai", "Mulai operasi", True),
            when("selesai", "Selesai operasi", True),
            long("temuan", "Temuan operasi", True),
            long("uraian", "Uraian tindakan", True),
            yes("jaringan_ke_pa", "Jaringan dikirim ke patologi anatomi"),
            num("perdarahan_ml", "Perdarahan (mL)", 0, 50_000),
            long("komplikasi", "Komplikasi"),
            long("instruksi_pasca_bedah", "Instruksi pasca-bedah", True),
        ),
    ),
    Form(
        "apgar_neonatal",
        "Neonatal APGAR Score",
        1,
        ("partograf.write", "rme.soap.write"),
        (
            pick("menit", "Menit penilaian", "1=Menit ke-1;5=Menit ke-5;10=Menit ke-10", True),
            scored(
                "appearance",
                "Warna kulit",
                ("0", "Biru/pucat seluruhnya", 0),
                ("1", "Tubuh merah, ekstremitas biru", 1),
                ("2", "Merah seluruhnya", 2),
            ),
            scored(
                "pulse",
                "Denyut jantung",
                ("0", "Tidak ada", 0),
                ("1", "< 100/menit", 1),
                ("2", "≥ 100/menit", 2),
            ),
            scored(
                "grimace",
                "Refleks",
                ("0", "Tidak ada respons", 0),
                ("1", "Meringis", 1),
                ("2", "Menangis/batuk/bersin", 2),
            ),
            scored(
                "activity",
                "Tonus otot",
                ("0", "Lemas", 0),
                ("1", "Sedikit fleksi", 1),
                ("2", "Gerak aktif", 2),
            ),
            scored(
                "respiration",
                "Pernapasan",
                ("0", "Tidak ada", 0),
                ("1", "Lemah/tidak teratur", 1),
                ("2", "Menangis kuat", 2),
            ),
        ),
        Score(
            total("appearance", "pulse", "grimace", "activity", "respiration"),
            (
                Band(0, "berat", "Asfiksia berat"),
                Band(4, "sedang", "Asfiksia sedang"),
                Band(7, "normal", "Normal"),
            ),
        ),
    ),
    Form(
        "asesmen_gizi",
        "Asesmen Gizi",
        1,
        ("nutrition.screening.write",),
        (
            dec("berat_kg", "Berat badan (kg)", 0.3, 400, True),
            dec("tinggi_cm", "Tinggi/panjang badan (cm)", 20, 250, True),
            dec("lila_cm", "Lingkar lengan atas (cm)", 3, 80),
            pick(
                "metode_skrining",
                "Metode skrining",
                "mst=MST;nrs_2002=NRS-2002;strong_kids=STRONGkids;lainnya=Lainnya",
                True,
            ),
            pick(
                "hasil_skrining",
                "Hasil skrining",
                "tidak_berisiko=Tidak berisiko;berisiko=Berisiko malnutrisi;malnutrisi=Malnutrisi",
                True,
            ),
            long("riwayat_makan", "Riwayat makan"),
            long("diagnosis_gizi", "Diagnosis gizi", True),
            long("intervensi", "Intervensi gizi", True),
            long("monitoring", "Rencana monitoring dan evaluasi"),
        ),
    ),
    Form(
        "manajemen_nyeri",
        "Manajemen Nyeri",
        1,
        ("nursing.care.write", "rme.soap.write"),
        (
            pick("skala", "Skala yang dipakai", "nrs=NRS;wong_baker=Wong-Baker;flacc=FLACC", True),
            num("skor_nrs", "Skor NRS", 0, 10),
            Fld(
                "skor_wong_baker",
                "Wajah Wong-Baker",
                "choice",
                options=tuple(Opt(str(p), f"Wajah {p}", p) for p in range(0, 11, 2)),
            ),
            _flacc(
                "flacc_wajah",
                "FLACC: wajah",
                "Tidak ada ekspresi/tersenyum",
                "Kadang meringis",
                "Sering/terus-menerus meringis",
            ),
            _flacc(
                "flacc_kaki",
                "FLACC: kaki",
                "Normal/rileks",
                "Gelisah/tegang",
                "Menendang/ditarik ke atas",
            ),
            _flacc(
                "flacc_aktivitas",
                "FLACC: aktivitas",
                "Tenang/bergerak mudah",
                "Menggeliat/tegang",
                "Melengkung/kaku/menyentak",
            ),
            _flacc(
                "flacc_menangis",
                "FLACC: menangis",
                "Tidak menangis",
                "Merintih/merengek",
                "Menangis terus/menjerit",
            ),
            _flacc(
                "flacc_kenyamanan",
                "FLACC: kenyamanan",
                "Nyaman/rileks",
                "Tenang bila disentuh/diajak bicara",
                "Sulit ditenangkan",
            ),
            txt("lokasi", "Lokasi nyeri"),
            txt("karakter", "Karakter nyeri"),
            txt("durasi", "Durasi/frekuensi"),
            long("intervensi", "Intervensi"),
            long("evaluasi", "Evaluasi"),
        ),
        Score(
            switch="skala",
            cases=(
                ("nrs", (Term("skor_nrs"),)),
                ("wong_baker", (Term("skor_wong_baker"),)),
                ("flacc", total(*FLACC)),
            ),
            bands=NYERI_BANDS,
        ),
    ),
    Form(
        "partograf",
        "Partograf Persalinan",
        1,
        ("partograf.write",),
        (
            num("gravida", "Gravida", 1, 20, True),
            num("para", "Para", 0, 20, True),
            num("abortus", "Abortus", 0, 20, True),
            when("mulai_persalinan", "Mulai persalinan aktif", True),
            when("ketuban_pecah", "Ketuban pecah"),
            rows(
                "observasi",
                "Observasi",
                (
                    when("waktu", "Waktu", True),
                    num("djj", "DJJ (x/menit)", 60, 220),
                    num("pembukaan_cm", "Pembukaan serviks (cm)", 0, 10),
                    num("penurunan_per5", "Penurunan kepala (per 5)", 0, 5),
                    num("kontraksi_per10", "Kontraksi per 10 menit", 0, 10),
                    num("durasi_kontraksi_detik", "Lama kontraksi (detik)", 0, 120),
                    num("nadi", "Nadi ibu (x/menit)", 20, 250),
                    num("td_sistolik", "TD sistolik", 40, 300),
                    num("td_diastolik", "TD diastolik", 20, 200),
                    dec("suhu", "Suhu (°C)", 30, 45),
                    pick(
                        "ketuban",
                        "Air ketuban",
                        "utuh=U (utuh);jernih=J (jernih);mekonium=M (mekonium);darah=D (darah);kering=K (kering)",
                    ),
                    num("molase", "Molase", 0, 3),
                    dec("oksitosin_unit", "Oksitosin (U/L)", 0, 100),
                    txt("catatan", "Catatan"),
                ),
                req=True,
                max_rows=200,
            ),
            long("catatan", "Catatan persalinan"),
        ),
    ),
    Form(
        "patologi_anatomi",
        "Patologi Anatomi",
        1,
        ("rme.soap.write", "lab.result.input"),
        (
            txt("jenis_spesimen", "Jenis spesimen", True),
            txt("lokasi_pengambilan", "Lokasi pengambilan", True),
            pick(
                "cara_pengambilan",
                "Cara pengambilan",
                "biopsi=Biopsi;eksisi=Eksisi;operasi=Operasi;sitologi=Sitologi;lainnya=Lainnya",
                True,
            ),
            when("waktu_pengambilan", "Waktu pengambilan", True),
            txt("fiksasi", "Cairan fiksasi"),
            long("keterangan_klinis", "Keterangan klinis", True),
            long("makroskopis", "Makroskopis"),
            long("mikroskopis", "Mikroskopis"),
            long("kesimpulan", "Kesimpulan"),
        ),
    ),
    Form(
        "surat_pulang_paksa",
        "Surat Pulang Paksa (APS)",
        1,
        ("rme.soap.write", "nursing.care.write"),
        (
            long("alasan", "Alasan pulang atas permintaan sendiri", True),
            yes("risiko_dijelaskan", "Risiko pulang paksa telah dijelaskan", True),
            *signer(),
        ),
    ),
    Form(
        "rekonsiliasi_obat",
        "Rekonsiliasi Obat",
        1,
        ("rx.write", "pharmacy.rx.review", "nursing.care.write"),
        (
            pick("tahap", "Tahap", "admisi=Admisi;transfer=Transfer;pulang=Pulang", True),
            pick(
                "sumber_informasi",
                "Sumber informasi",
                "pasien=Pasien;keluarga=Keluarga;resep_lama=Resep lama;lainnya=Lainnya",
                True,
            ),
            rows(
                "obat",
                "Daftar obat",
                (
                    txt("nama_obat", "Nama obat", True),
                    txt("dosis", "Dosis", True),
                    txt("frekuensi", "Frekuensi", True),
                    pick(
                        "rute",
                        "Rute",
                        "oral=Oral;iv=IV;im=IM;sc=SC;topikal=Topikal;inhalasi=Inhalasi;lainnya=Lainnya",
                    ),
                    pick(
                        "tindak_lanjut", "Tindak lanjut", "lanjut=Lanjut;ubah=Ubah;stop=Stop", True
                    ),
                    txt("keterangan", "Keterangan"),
                ),
            ),
            long("catatan", "Catatan"),
        ),
    ),
    Form(
        "surat_kematian",
        "Surat Kematian",
        1,
        ("rme.soap.write",),
        (
            when("waktu_kematian", "Waktu kematian", True),
            pick(
                "tempat",
                "Tempat kematian",
                "igd=IGD;rawat_inap=Rawat inap;icu=ICU;ok=Kamar operasi;doa=Meninggal sebelum tiba (DOA);lainnya=Lainnya",
                True,
            ),
            txt("sebab_langsung", "Sebab langsung", True),
            txt("sebab_antara", "Sebab antara"),
            txt("sebab_dasar", "Sebab dasar", True),
            long("kondisi_lain", "Kondisi lain yang berkontribusi"),
            pick(
                "cara_kematian",
                "Cara kematian",
                "wajar=Wajar;tidak_wajar=Tidak wajar;penyelidikan=Dalam penyelidikan",
                True,
            ),
            yes("otopsi", "Dilakukan otopsi"),
        ),
    ),
    Form(
        "surgical_safety_checklist",
        "Surgical Safety Checklist (WHO)",
        1,
        ("rme.soap.write", "nursing.care.write"),
        (
            yes(
                "si_identitas",
                "Sign in: identitas, lokasi, prosedur, persetujuan dikonfirmasi",
                True,
            ),
            yes("si_lokasi_ditandai", "Sign in: lokasi operasi ditandai", True),
            yes("si_mesin_anestesi", "Sign in: mesin dan obat anestesi dicek", True),
            yes("si_oksimeter", "Sign in: pulse oksimeter terpasang dan berfungsi", True),
            pick("si_alergi", "Sign in: alergi", "tidak_ada=Tidak ada;ada=Ada", True),
            pick(
                "si_jalan_napas",
                "Sign in: risiko jalan napas sulit/aspirasi",
                "tidak=Tidak;ya=Ya, alat dan bantuan tersedia",
                True,
            ),
            pick(
                "si_perdarahan",
                "Sign in: risiko perdarahan > 500 mL (anak 7 mL/kg)",
                "tidak=Tidak;ya=Ya, akses IV dan cairan siap",
                True,
            ),
            yes("to_perkenalan", "Time out: anggota tim memperkenalkan diri", True),
            yes("to_konfirmasi", "Time out: pasien, lokasi, dan prosedur dikonfirmasi", True),
            pick(
                "to_antibiotik",
                "Time out: antibiotik profilaksis 60 menit terakhir",
                "diberikan=Diberikan;tidak_perlu=Tidak diperlukan",
                True,
            ),
            pick(
                "to_pencitraan",
                "Time out: pencitraan penting ditampilkan",
                "ya=Ya;tidak_perlu=Tidak diperlukan",
                True,
            ),
            yes("so_prosedur_dicatat", "Sign out: nama prosedur dicatat", True),
            yes("so_hitung_lengkap", "Sign out: hitungan instrumen, kasa, jarum lengkap", True),
            yes("so_label_spesimen", "Sign out: spesimen diberi label", True),
            long("so_masalah_alat", "Sign out: masalah alat"),
            long("so_perhatian_pemulihan", "Sign out: perhatian utama untuk pemulihan"),
        ),
    ),
    Form(
        "transfer_antar_unit",
        "Transfer Pasien Antar-Unit",
        1,
        ("nursing.care.write", "rme.soap.write"),
        (
            txt("unit_asal", "Unit asal", True),
            txt("unit_tujuan", "Unit tujuan", True),
            when("waktu_transfer", "Waktu transfer", True),
            long("alasan", "Alasan transfer", True),
            long("kondisi", "Kondisi pasien saat transfer", True),
            *vitals(),
            pick("kesadaran", "Kesadaran", KESADARAN, True),
            long("alat_terpasang", "Alat terpasang"),
            long("obat_diberikan", "Obat yang sudah diberikan"),
            txt("petugas_pengantar", "Petugas pengantar", True),
            txt("petugas_penerima", "Petugas penerima", True),
        ),
    ),
    Form(
        "resume_medis",
        "Resume Medis",
        1,
        ("rme.resume.write",),
        (
            long("anamnesis", "Ringkasan anamnesis", True),
            long("pemeriksaan_fisik", "Pemeriksaan fisik", True),
            long("penunjang", "Hasil penunjang penting"),
            long("diagnosis_utama", "Diagnosis utama", True),
            long("diagnosis_sekunder", "Diagnosis sekunder"),
            long("tindakan", "Tindakan/prosedur"),
            long("terapi", "Terapi selama perawatan", True),
            pick(
                "kondisi_pulang",
                "Kondisi pulang",
                "sembuh=Sembuh;membaik=Membaik;belum_sembuh=Belum sembuh;meninggal=Meninggal",
                True,
            ),
            pick(
                "cara_pulang",
                "Cara pulang",
                "persetujuan=Atas persetujuan dokter;aps=Atas permintaan sendiri;rujuk=Dirujuk;meninggal=Meninggal",
                True,
            ),
            long("obat_pulang", "Obat pulang"),
            long("instruksi", "Instruksi tindak lanjut", True),
            day("tanggal_kontrol", "Tanggal kontrol"),
        ),
    ),
)

FORMS: dict[str, Form] = {f.code: f for f in _FORMS}


# ---------- validasi ----------


def _number(f: Fld, v: Any, path: str, integer: bool) -> int | float:
    if (
        isinstance(v, bool)
        or not isinstance(v, int | float)
        or (integer and not isinstance(v, int))
    ):
        raise DossierError(path, "type")
    if v != v or v in (float("inf"), float("-inf")):
        raise DossierError(path, "type")
    if (f.min is not None and v < f.min) or (f.max is not None and v > f.max):
        raise DossierError(path, "range")
    return v


def _string(v: Any, path: str, limit: int) -> str | None:
    if not isinstance(v, str):
        raise DossierError(path, "type")
    s = v.strip()
    if len(s) > limit:
        raise DossierError(path, "too_long")
    return s or None


def _value(f: Fld, v: Any, path: str) -> Any:  # noqa: C901, PLR0911, PLR0912 - satu cabang per tipe
    t = f.type
    if t in ("text", "longtext"):
        return _string(v, path, MAX_TEXT if t == "text" else MAX_LONGTEXT)
    if t == "bool":
        if not isinstance(v, bool):
            raise DossierError(path, "type")
        return v
    if t in ("int", "decimal"):
        return _number(f, v, path, integer=t == "int")
    if t in ("date", "datetime", "time"):
        s = _string(v, path, 40)
        if s is None:
            return None
        try:
            parsed = {"date": date, "datetime": datetime, "time": time}[t].fromisoformat(s)
        except ValueError:
            raise DossierError(path, "format") from None
        if isinstance(parsed, datetime) and parsed.tzinfo is None:
            raise DossierError(path, "timezone")
        return parsed.isoformat()
    codes = {o.code for o in f.options}
    if t == "choice":
        if not isinstance(v, str) or v not in codes:
            raise DossierError(path, "option")
        return v
    if t == "multichoice":
        if not isinstance(v, list) or any(not isinstance(x, str) or x not in codes for x in v):
            raise DossierError(path, "option")
        return sorted(set(v))
    if not isinstance(v, list):
        raise DossierError(path, "type")
    if len(v) > f.max_rows:
        raise DossierError(path, "too_many_rows")
    return [_row(f, r, f"{path}[{i}]") for i, r in enumerate(v)]


def _row(f: Fld, r: Any, path: str) -> dict[str, Any]:
    if not isinstance(r, dict):
        raise DossierError(path, "type")
    cols = {c.code: c for c in f.columns}
    out: dict[str, Any] = {}
    for k, v in r.items():
        if k not in cols:
            raise DossierError(path, "unknown_field")
        nv = None if v is None else _value(cols[k], v, f"{path}.{k}")
        if nv is not None:
            out[k] = nv
    for c in f.columns:
        if c.required and c.code not in out:
            raise DossierError(f"{path}.{c.code}", "required")
    return out


def validate(form: Form, data: Any) -> dict[str, Any]:
    """Normalisasi isian. Field wajib tidak diperiksa di sini (draf boleh belum lengkap)."""
    if not isinstance(data, dict):
        raise DossierError("data", "type")
    out: dict[str, Any] = {}
    for k, v in data.items():
        f = form.by_code.get(k)
        if f is None:
            raise DossierError("data", "unknown_field")  # kunci asing tidak dipantulkan
        nv = None if v is None else _value(f, v, k)
        if nv is not None and nv != []:
            out[k] = nv
    return out


def _terms(form: Form, data: dict[str, Any]) -> tuple[Term, ...] | None:
    s = form.score
    if s is None:
        return ()
    if s.switch is None:
        return s.terms
    return dict(s.cases).get(data.get(s.switch, ""))


def missing_required(form: Form, data: dict[str, Any]) -> list[str]:
    out = [f.code for f in form.fields if f.required and f.code not in data]
    terms = _terms(form, data)
    if terms is None:
        out.append(form.score.switch)  # type: ignore[union-attr]
    else:
        out += [
            t.field for t in terms if not t.optional and t.column is None and t.field not in data
        ]
    return list(dict.fromkeys(out))


def compute(form: Form, data: dict[str, Any]) -> tuple[Decimal | None, str | None]:
    terms = _terms(form, data)
    if form.score is None or not terms:
        return None, None
    acc = Decimal(0)
    for t in terms:
        v = data.get(t.field)
        if v is None:
            if t.optional or t.column is not None:
                continue
            return None, None
        f = form.by_code[t.field]
        if f.type == "choice":
            val = Decimal(next(o.points or 0 for o in f.options if o.code == v))
        elif f.type == "rows":
            val = sum((Decimal(str(r.get(t.column, 0))) for r in v), Decimal(0))
        else:
            val = Decimal(str(v))
        acc += t.sign * val
    band = None
    for b in form.score.bands:
        if acc >= Decimal(str(b.min)):
            band = b.code
    return acc, band


def band_label(form: Form, code: str | None) -> str | None:
    if form.score is None or code is None:
        return None
    return next((b.label for b in form.score.bands if b.code == code), None)


def catalog() -> list[dict[str, Any]]:
    out = []
    for f in _FORMS:
        d = asdict(f)
        d.pop("by_code", None)
        out.append(d)
    return out
