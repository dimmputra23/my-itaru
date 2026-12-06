import { describe, expect, it } from "vitest";
import { type Fld, fromData, isoToLocal, toData } from "../src/modules/rme/dossierForm";

const f = (code: string, type: Fld["type"], extra: Partial<Fld> = {}): Fld => ({
  code,
  label: code,
  type,
  required: false,
  min: null,
  max: null,
  options: [],
  columns: [],
  max_rows: 100,
  ...extra,
});

const FIELDS: Fld[] = [
  f("nama", "text"),
  f("setuju", "bool"),
  f("nadi", "int"),
  f("suhu", "decimal"),
  f("waktu", "datetime"),
  f("pilihan", "multichoice", { options: [{ code: "a", label: "A", points: null }] }),
  f("intake", "rows", { columns: [f("waktu", "time"), f("volume_ml", "int")] }),
];

describe("konversi isian dossier", () => {
  it("membuang kosong, mengubah tipe, dan baris kosong", () => {
    const data = toData(FIELDS, {
      nama: "  Ani ",
      setuju: "false",
      nadi: "80",
      suhu: "",
      waktu: "",
      pilihan: [],
      intake: [{ waktu: "08:00", volume_ml: "500" }, { waktu: "", volume_ml: "" }],
    });
    expect(data).toEqual({ nama: "Ani", setuju: false, nadi: 80, intake: [{ waktu: "08:00", volume_ml: 500 }] });
  });

  it("angka tidak valid dikirim apa adanya agar server menolak", () => {
    expect(toData([f("nadi", "int")], { nadi: "abc" })).toEqual({ nadi: "abc" });
  });

  it("datetime dikirim ISO berzona dan kembali sebagai waktu lokal", () => {
    const out = toData([f("waktu", "datetime")], { waktu: "2026-12-06T08:30" });
    expect(String(out.waktu)).toMatch(/Z$/);
    expect(isoToLocal(String(out.waktu))).toBe("2026-12-06T08:30");
  });

  it("fromData lalu toData kembali ke data yang sama", () => {
    const data = { nama: "Ani", setuju: true, nadi: 70, pilihan: ["a"], intake: [{ waktu: "09:00", volume_ml: 100 }] };
    expect(toData(FIELDS, fromData(FIELDS, data))).toEqual(data);
  });
});
