import { describe, expect, it } from "vitest";
import { validatePatient } from "../src/modules/registration/NewPatient";

const base = { full_name: "Ani", birth_date: "1990-01-01", sex: "female" as const, nik: "", phone: "", address_line: "" };

describe("validatePatient", () => {
  it("lolos dengan field wajib saja", () => expect(validatePatient(base)).toEqual([]));
  it("menolak NIK bukan 16 digit dan HP pendek", () => {
    expect(validatePatient({ ...base, nik: "123", phone: "0812" })).toEqual(["NIK harus 16 digit.", "No. HP minimal 10 digit."]);
  });
  it("mewajibkan nama dan tanggal lahir", () => {
    expect(validatePatient({ ...base, full_name: " ", birth_date: "" })).toHaveLength(2);
  });
});
