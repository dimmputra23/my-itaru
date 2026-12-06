import type { Schemas } from "@myitaru/api-client";
import { useCallback, useState } from "react";
import { Badge, Button, Card, ErrorBanner, Field, Input, Select } from "../../components/ui";
import { type ApiFailure, api, unwrap } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { attempt, useLoad } from "../../lib/useLoad";
import { PROFESSION, Table } from "./shared";

type Profession = Schemas["EmployeeCreate"]["profession"];
type Form = {
  employee_no: string;
  full_name: string;
  unit: string;
  position: string;
  profession: Profession;
  work_phone: string;
  work_email: string;
  hired_on: string;
  str_number: string;
  str_expires_on: string;
  sip_number: string;
  sip_expires_on: string;
  staff_user_id: string;
  is_active: boolean;
};
const EMPTY: Form = {
  employee_no: "",
  full_name: "",
  unit: "",
  position: "",
  profession: "keperawatan",
  work_phone: "",
  work_email: "",
  hired_on: "",
  str_number: "",
  str_expires_on: "",
  sip_number: "",
  sip_expires_on: "",
  staff_user_id: "",
  is_active: true,
};
const OPTIONAL = ["work_phone", "work_email", "hired_on", "str_number", "str_expires_on", "sip_number", "sip_expires_on", "staff_user_id"] as const;

/** Kolom kosong dikirim null agar server mengosongkan, bukan string kosong yang ditolak validasi. */
function toBody(f: Form) {
  const body: Record<string, unknown> = { full_name: f.full_name.trim(), unit: f.unit.trim(), position: f.position.trim(), profession: f.profession, is_active: f.is_active };
  for (const k of OPTIONAL) body[k] = f[k].trim() || null;
  return body;
}

/** Direktori staf (EMP-04) untuk semua staf; SDM bisa menambah dan mengubah data pegawai. */
export function Directory() {
  const { can } = useAuth();
  const manage = can("hr.employee.manage");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const load = useCallback(
    async () => (await unwrap(api.GET("/api/v1/hr/employees", { params: { query: { q: query || undefined, include_inactive: manage || undefined } } }))).items ?? [],
    [query, manage],
  );
  const { data, error, reload } = useLoad(load);
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [form, setForm] = useState<Form>(EMPTY);
  const [actionError, setActionError] = useState<ApiFailure | null>(null);

  async function edit(id: string) {
    const err = await attempt(async () => {
      const e = await unwrap(api.GET("/api/v1/hr/employees/{employee_id}", { params: { path: { employee_id: id } } }));
      setForm({
        ...EMPTY,
        ...Object.fromEntries(Object.entries(e).map(([k, v]) => [k, v ?? ""])),
        profession: e.profession as Profession,
        is_active: e.is_active,
      } as Form);
      setEditing(id);
    });
    setActionError(err);
  }

  async function save() {
    const err = await attempt(() =>
      editing === "new"
        ? unwrap(api.POST("/api/v1/hr/employees", { body: { ...toBody(form), employee_no: form.employee_no.trim() } as Schemas["EmployeeCreate"] }))
        : unwrap(api.PATCH("/api/v1/hr/employees/{employee_id}", { params: { path: { employee_id: editing as string } }, body: toBody(form) as Schemas["EmployeeUpdate"] })),
    );
    setActionError(err);
    if (!err) {
      setEditing(null);
      await reload();
    }
  }

  const text = (key: keyof Form, label: string, type = "text", hint?: string) => (
    <Field label={label} hint={hint}>
      <Input type={type} value={form[key] as string} onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
    </Field>
  );

  return (
    <div className="flex flex-col gap-4">
      <ErrorBanner error={error ?? actionError} />
      {editing && (
        <Card title={editing === "new" ? "Pegawai baru" : "Ubah data pegawai"}>
          <div className="grid gap-3 md:grid-cols-3">
            {editing === "new" && text("employee_no", "No. Pegawai")}
            {text("full_name", "Nama lengkap + gelar")}
            {text("unit", "Kode unit", "text", "huruf kecil/angka/_ , mis. igd, rawat_inap")}
            {text("position", "Jabatan")}
            <Field label="Profesi">
              <Select value={form.profession} onChange={(e) => setForm({ ...form, profession: e.target.value as Profession })}>
                {Object.entries(PROFESSION).map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </Select>
            </Field>
            {text("hired_on", "Tanggal masuk", "date")}
            {text("work_phone", "Telepon kerja")}
            {text("work_email", "Email kerja", "email")}
            {text("staff_user_id", "ID akun staf (opsional)", "text", "UUID akun login untuk portal pegawai")}
            {text("str_number", "No. STR")}
            {text("str_expires_on", "STR berlaku s.d.", "date")}
            {text("sip_number", "No. SIP")}
            {text("sip_expires_on", "SIP berlaku s.d.", "date")}
            <label className="flex items-center gap-2 text-sm font-semibold text-slate-700">
              <input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} /> Aktif
            </label>
          </div>
          <div className="mt-3 flex gap-2">
            <Button onClick={() => void save()}>Simpan</Button>
            <Button variant="secondary" onClick={() => setEditing(null)}>
              Batal
            </Button>
          </div>
        </Card>
      )}
      <Card
        title="Direktori Pegawai"
        actions={
          manage && (
            <Button
              onClick={() => {
                setForm(EMPTY);
                setEditing("new");
              }}
            >
              + Pegawai
            </Button>
          )
        }
      >
        <form
          className="mb-3 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            setQuery(q.trim());
          }}
        >
          <Input aria-label="Cari pegawai" placeholder="Nama, no. pegawai, atau jabatan (min. 2 huruf)" value={q} onChange={(e) => setQ(e.target.value)} className="flex-1" />
          <Button type="submit" variant="secondary" disabled={q.trim().length === 1}>
            Cari
          </Button>
        </form>
        <Table head={["Nama", "Unit", "Jabatan", "Profesi", "Kontak kerja", ""]} empty={data?.length === 0}>
          {data?.map((e) => (
            <tr key={e.id}>
              <td className="px-2 py-2">
                <span className="font-semibold">{e.full_name}</span>
                <span className="block text-xs text-slate-500">{e.employee_no}</span>
              </td>
              <td className="px-2 py-2">{e.unit}</td>
              <td className="px-2 py-2">{e.position}</td>
              <td className="px-2 py-2">{PROFESSION[e.profession] ?? e.profession}</td>
              <td className="px-2 py-2 text-xs">
                {e.work_phone ?? "—"}
                <span className="block">{e.work_email ?? ""}</span>
              </td>
              <td className="px-2 py-2 text-right">
                {!e.is_active && <Badge tone="slate">Nonaktif</Badge>}
                {manage && (
                  <Button variant="secondary" className="ml-2" onClick={() => void edit(e.id)}>
                    Ubah
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
