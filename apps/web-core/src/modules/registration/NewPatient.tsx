import type { Schemas } from "@myitaru/api-client";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { ApiFailure, api, unwrap } from "../../lib/api";

type Form = { full_name: string; birth_date: string; sex: Schemas["PatientCreate"]["sex"]; nik: string; phone: string; address_line: string };
const EMPTY: Form = { full_name: "", birth_date: "", sex: "female", nik: "", phone: "", address_line: "" };

/** Validasi ringan di klien hanya untuk umpan balik cepat; server tetap sumber kebenaran. */
export function validatePatient(f: Form): string[] {
  const problems: string[] = [];
  if (!f.full_name.trim()) problems.push("Nama lengkap wajib diisi.");
  if (!f.birth_date) problems.push("Tanggal lahir wajib diisi.");
  if (f.nik && !/^\d{16}$/.test(f.nik)) problems.push("NIK harus 16 digit.");
  if (f.phone && !/^\+?\d{10,15}$/.test(f.phone)) problems.push("No. HP minimal 10 digit.");
  return problems;
}

export function NewPatient() {
  const navigate = useNavigate();
  const [form, setForm] = useState<Form>(EMPTY);
  const [error, setError] = useState<ApiFailure | null>(null);
  const [busy, setBusy] = useState(false);
  const problems = validatePatient(form);
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setForm((f) => ({ ...f, [k]: v }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await unwrap(
        api.POST("/api/v1/patients", {
          body: {
            full_name: form.full_name.trim(),
            birth_date: form.birth_date,
            sex: form.sex,
            nik: form.nik || null,
            phone: form.phone || null,
            address_line: form.address_line.trim() || null,
          },
        }),
      );
      setForm(EMPTY);
      navigate(`/pasien/${created.id}`);
    } catch (err) {
      setError(err as ApiFailure);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Pasien Baru">
      <form onSubmit={submit} className="grid gap-3 md:grid-cols-2">
        <Field label="Nama lengkap">
          <Input autoComplete="off" value={form.full_name} onChange={(e) => set("full_name", e.target.value)} />
        </Field>
        <Field label="Tanggal lahir">
          <Input type="date" value={form.birth_date} onChange={(e) => set("birth_date", e.target.value)} />
        </Field>
        <Field label="Jenis kelamin">
          <Select value={form.sex} onChange={(e) => set("sex", e.target.value as Form["sex"])}>
            <option value="female">Perempuan</option>
            <option value="male">Laki-laki</option>
            <option value="other">Lainnya</option>
            <option value="unknown">Tidak diketahui</option>
          </Select>
        </Field>
        <Field label="NIK" hint="Disimpan terenkripsi; hanya ditampilkan tersamar.">
          <Input inputMode="numeric" autoComplete="off" value={form.nik} onChange={(e) => set("nik", e.target.value.replace(/\D/g, ""))} />
        </Field>
        <Field label="No. HP">
          <Input inputMode="tel" autoComplete="off" value={form.phone} onChange={(e) => set("phone", e.target.value.replace(/[^\d+]/g, ""))} />
        </Field>
        <Field label="Alamat">
          <Input autoComplete="off" value={form.address_line} onChange={(e) => set("address_line", e.target.value)} />
        </Field>
        <div className="flex flex-col gap-2 md:col-span-2">
          {problems.length > 0 && <ul className="list-inside list-disc text-xs text-amber-800">{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
          <ErrorBanner error={error} />
          <div>
            <Button type="submit" disabled={busy || problems.length > 0}>
              {busy ? "Menyimpan…" : "Simpan & buat No. RM"}
            </Button>
          </div>
        </div>
      </form>
    </Card>
  );
}
