// Uji tipe (dijalankan lewat `tsc --noEmit`): client mengikuti kontrak.
import { type ApiClient, createApiClient, type Schemas } from "../src/index";

const api: ApiClient = createApiClient();

export async function contractShapes(): Promise<void> {
  const me = await api.GET("/auth/me");
  if (me.data) {
    const perms: string[] = me.data.permissions;
    void perms;
  }
  const d = await api.POST("/api/v1/encounters/{encounter_id}/dossiers", {
    params: { path: { encounter_id: "00000000-0000-0000-0000-000000000000" } },
    body: { form_code: "risiko_jatuh_morse", data: {} },
  });
  if (d.data) {
    const missing: string[] = d.data.missing_required;
    const score: number | null = d.data.score;
    void missing;
    void score;
  }
  if (d.error) {
    const code: string = d.error.error.code;
    void code;
  }
  // @ts-expect-error path tidak ada di kontrak
  await api.GET("/api/v1/tidak-ada");
  // @ts-expect-error body wajib berisi form_code
  await api.POST("/api/v1/encounters/{encounter_id}/dossiers", { params: { path: { encounter_id: "x" } }, body: { data: {} } });
}

export type Profile = Schemas["StaffProfile"];
