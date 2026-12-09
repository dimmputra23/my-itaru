#!/usr/bin/env node
// E2E lintas layanan di stack nyata (D1). Satu baris PASS/FAIL/SKIP per langkah; exit 1 bila ada FAIL.
// Semua lewat security-edge (ADR-0013). Tanpa mock: integrasi tanpa kredensial harus 503 atau SKIP.
// Menulis pasien + kunjungan uji (sintetis) ke DB stack → jangan arahkan ke produksi.
// Tidak mencetak password, cookie, nama, No. RM, atau NIK.
//
// Env: E2E_STAFF_USERNAME/E2E_STAFF_PASSWORD (wajib; peran pendaftaran_rm, izin patient.register)
//      E2E_ADMIN_USERNAME/E2E_ADMIN_PASSWORD (wajib; izin audit.read, mis. super_admin;
//        langkah B4 butuh juga pharmacy.stock.manage, safety.rules.manage, rx.write, tanpa itu SKIP)
//      EDGE_URL=http://127.0.0.1:8100  WEB_URL=http://127.0.0.1:4173  WA_URL=http://127.0.0.1:8000
//      WA_GATEWAY_URL / WA_GATEWAY_TOKEN: samakan dengan env security-edge (kosong → OTP wajib 503)
//      E2E_OTP_PHONE: nomor uji milik tim; hanya dipakai bila WA terkonfigurasi (tanpa itu OTP di-SKIP)

const env = process.env;
const EDGE = (env.EDGE_URL || "http://127.0.0.1:8100").replace(/\/$/, "");
const WEB = (env.WEB_URL || "http://127.0.0.1:4173").replace(/\/$/, "");
const WA = (env.WA_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const waConfigured = Boolean(env.WA_GATEWAY_URL && env.WA_GATEWAY_TOKEN);

const counts = { PASS: 0, FAIL: 0, SKIP: 0 };
const ctx = {};

function report(status, name, note = "") {
  counts[status]++;
  console.log(`${status.padEnd(4)}  ${name}${note ? ` — ${note}` : ""}`);
}

// fn: lempar Error → FAIL; kembalikan {skip: "alasan"} → SKIP; selain itu PASS.
async function step(name, fn) {
  try {
    const r = await fn();
    if (r && r.skip) report("SKIP", name, r.skip);
    else report("PASS", name, (r && r.note) || "");
  } catch (e) {
    report("FAIL", name, e.message);
  }
}

function expect(cond, msg) {
  if (!cond) throw new Error(msg);
}

async function http(base, path, { method = "GET", cookie, body } = {}) {
  const headers = {};
  if (cookie) headers.cookie = cookie;
  if (body !== undefined) headers["content-type"] = "application/json";
  const res = await fetch(base + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    redirect: "manual",
    signal: AbortSignal.timeout(15000),
  });
  const text = await res.text();
  let json;
  try {
    json = JSON.parse(text);
  } catch {
    json = undefined;
  }
  return { status: res.status, json, text, headers: res.headers };
}

function sessionCookie(res, name) {
  const raw = res.headers.getSetCookie().find((c) => c.startsWith(`${name}=`));
  return raw ? raw.split(";")[0] : undefined;
}

const syntheticPhone = () => `+62899${String(Date.now()).slice(-8)}`;
const today = new Date().toISOString().slice(0, 10);

await step("edge /health database ok", async () => {
  const r = await http(EDGE, "/health");
  expect(r.status === 200 && r.json?.checks?.database === "ok", `status ${r.status}`);
});

async function login(who) {
  const u = env[`E2E_${who}_USERNAME`];
  const pw = env[`E2E_${who}_PASSWORD`];
  if (!u || !pw) throw new Error(`E2E_${who}_USERNAME/E2E_${who}_PASSWORD belum diisi`);
  const r = await http(EDGE, "/auth/login", { method: "POST", body: { username: u, password: pw } });
  const cookie = sessionCookie(r, "myitaru_session");
  expect(r.status === 200 && cookie, `status ${r.status}`);
  return cookie;
}

async function requirePerms(cookie, perms) {
  expect(cookie, "tanpa sesi");
  const r = await http(EDGE, "/auth/me", { cookie });
  expect(r.status === 200, `status ${r.status}`);
  const missing = perms.filter((p) => !(r.json?.permissions ?? []).includes(p));
  expect(missing.length === 0, `izin kurang: ${missing.join(",")}`);
}

await step("login staf pendaftaran + izin patient.register", async () => {
  ctx.staff = await login("STAFF");
  await requirePerms(ctx.staff, ["patient.register"]);
});

await step("login admin + izin audit.read", async () => {
  ctx.admin = await login("ADMIN");
  await requirePerms(ctx.admin, ["audit.read"]);
});

await step("gateway → core-api: buat pasien", async () => {
  expect(ctx.staff, "tanpa sesi staf");
  ctx.birth = "1990-01-01";
  const r = await http(EDGE, "/api/v1/patients", {
    method: "POST",
    cookie: ctx.staff,
    body: {
      full_name: `E2E Uji ${Date.now()}`,
      birth_date: ctx.birth,
      sex: "unknown",
      phone: waConfigured && env.E2E_OTP_PHONE ? env.E2E_OTP_PHONE : syntheticPhone(),
    },
  });
  expect(r.status === 201 || r.status === 200, `status ${r.status}`);
  ctx.patient = r.json?.id;
  ctx.mrn = r.json?.mrn;
  expect(ctx.patient && /^[0-9]{8}$/.test(ctx.mrn ?? ""), "id/No. RM tidak ada di jawaban");
});

await step("gateway → core-api: buka kunjungan EMER", async () => {
  expect(ctx.patient, "tanpa pasien");
  const r = await http(EDGE, "/api/v1/encounters", {
    method: "POST",
    cookie: ctx.staff,
    body: { patient_id: ctx.patient, encounter_class: "EMER", payer_type: "umum" },
  });
  expect(r.status === 201 || r.status === 200, `status ${r.status}`);
  ctx.encounter = r.json?.id;
  expect(ctx.encounter, "id kunjungan tidak ada");
});

await step("kunjungan tampil di daftar pasien", async () => {
  expect(ctx.encounter, "tanpa kunjungan");
  const r = await http(EDGE, `/api/v1/patients/${ctx.patient}/encounters`, { cookie: ctx.staff });
  const list = Object.values(r.json ?? {}).flat(); // kontrak: objek berkunci → array EncounterView
  expect(r.status === 200 && list.some((e) => e.id === ctx.encounter), `status ${r.status}`);
});

await step("audit verify: rantai utuh", async () => {
  expect(ctx.admin, "tanpa sesi admin");
  const r = await http(EDGE, "/admin/audit/verify", { cookie: ctx.admin });
  expect(r.status === 200, `status ${r.status}`);
  expect(r.json?.intact === true, `intact=${r.json?.intact} first_broken_id=${r.json?.first_broken_id}`);
  return { note: `checked=${r.json.checked}` };
});

await step("integrasi BPJS/SATUSEHAT: status konfigurasi jujur", async () => {
  expect(ctx.staff, "tanpa sesi staf");
  const r = await http(EDGE, "/api/v1/integrations/status", { cookie: ctx.staff });
  expect(r.status === 200, `status ${r.status}`);
  const s = r.json?.satusehat?.configured;
  const b = r.json?.bpjs_vclaim?.configured;
  expect(typeof s === "boolean" && typeof b === "boolean", "flag configured tidak ada");
  // shortcut: alur upstream nyata (kirim FHIR/SEP) butuh kredensial sandbox; tambah saat owner memberi akses.
  return { skip: `alur upstream tidak diuji (satusehat=${s}, bpjs=${b})` };
});

await step(`portal OTP: ${waConfigured ? "202 terkirim" : "503 WA belum dikonfigurasi"}`, async () => {
  expect(ctx.mrn, "tanpa pasien");
  if (waConfigured && !env.E2E_OTP_PHONE) return { skip: "WA terkonfigurasi tapi E2E_OTP_PHONE kosong" };
  const r = await http(EDGE, "/portal/auth/otp", {
    method: "POST",
    body: { medical_record_no: ctx.mrn, birth_date: ctx.birth },
  });
  if (waConfigured) {
    expect(r.status === 202 && r.json?.challenge_id, `status ${r.status}`);
    return { note: "kode dikirim ke nomor uji; verifikasi manual" };
  }
  expect(r.status === 503, `harus 503 tanpa WA_GATEWAY_URL/TOKEN, dapat ${r.status}`);
});

await step("portal OTP: input tak valid ditolak (4xx)", async () => {
  const r = await http(EDGE, "/portal/auth/otp", {
    method: "POST",
    body: { medical_record_no: "x", birth_date: today },
  });
  // Tanpa WA, 503 dicek lebih dulu (fail-closed) → juga diterima.
  expect((r.status >= 400 && r.status < 500) || (!waConfigured && r.status === 503), `status ${r.status}`);
});

await step("/api/v1/patient/* menolak cookie staf (ADR-0040)", async () => {
  expect(ctx.staff, "tanpa sesi staf");
  const r = await http(EDGE, "/api/v1/patient/profile", { cookie: ctx.staff });
  expect(r.status === 401 || r.status === 403, `status ${r.status}`);
});

await step("/api/v1/patient/* menolak tanpa sesi", async () => {
  const r = await http(EDGE, "/api/v1/patient/profile");
  expect(r.status === 401, `status ${r.status}`);
});

await step("portal /portal/auth/me tanpa sesi pasien → 401", async () => {
  const r = await http(EDGE, "/portal/auth/me", { cookie: ctx.staff });
  expect(r.status === 401, `status ${r.status}`);
});

await step("web-core build tersaji (index + aset JS)", async () => {
  const r = await http(WEB, "/");
  expect(r.status === 200 && r.text.includes('id="root"'), `status ${r.status}`);
  const src = r.text.match(/<script[^>]+src="([^"]+\.js)"/)?.[1];
  expect(src, "tag script modul tidak ada");
  expect(!src.includes("/@vite/") && !src.includes("/src/"), "ini dev server, bukan hasil build");
  const a = await http(WEB, src.startsWith("/") ? src : `/${src}`);
  expect(a.status === 200 && /javascript/.test(a.headers.get("content-type") ?? ""), `aset ${a.status}`);
});

await step("WA gateway health /api/v1/status", async () => {
  const r = await http(WA, "/api/v1/status");
  expect(r.status === 200 && typeof r.json?.whatsapp?.configured === "boolean", `status ${r.status}`);
  return { note: `configured=${r.json.whatsapp.configured}` };
});

// B4 (ADR-0041): data master sintetis berakhiran waktu; tidak menyentuh pasien.
const B4_PERMS = ["pharmacy.stock.manage", "safety.rules.manage", "rx.write"];
await step("B4: master zat aktif, kandungan item, interaksi zat", async () => {
  expect(ctx.admin, "tanpa sesi admin");
  const me = await http(EDGE, "/auth/me", { cookie: ctx.admin });
  const missing = B4_PERMS.filter((p) => !(me.json?.permissions ?? []).includes(p));
  if (missing.length) return { skip: `admin tanpa izin ${missing.join(",")}` };
  const ts = String(Date.now()).slice(-9);
  const post = (path, body, method = "POST") => http(EDGE, path, { method, cookie: ctx.admin, body });
  const [a, b] = [`E2EA${ts}`, `E2EB${ts}`];
  for (const body of [
    { code: a, name: `E2E zat A ${ts}`, max_per_dose: 500, max_per_day: 1000, dose_unit: "mg" },
    { code: b, name: `E2E zat B ${ts}` },
  ]) {
    const r = await post("/api/v1/safety/ingredients", body);
    expect(r.status === 201 || r.status === 200, `zat ${r.status}`);
  }
  ctx.b4 = {};
  for (const k of ["i1", "i2", "i3"]) {
    const r = await post("/api/v1/pharmacy/items", { code: `E2E_${k}_${ts}`, name: `E2E obat ${k} ${ts}`, kind: "obat", uom: "tablet" });
    expect(r.status === 201 || r.status === 200, `item ${r.status}`);
    ctx.b4[k] = r.json?.id;
  }
  for (const [k, code, amount] of [["i1", a, 500], ["i2", b, 10]]) {
    const r = await post(`/api/v1/safety/items/${ctx.b4[k]}/ingredients`, { ingredients: [{ ingredient_code: code, amount, unit: "mg" }] }, "PUT");
    expect(r.status === 200, `kandungan ${r.status}`);
  }
  const r = await post("/api/v1/safety/ingredient-interactions", { ingredient_a: a, ingredient_b: b, severity: "mayor", description: "E2E interaksi sintetis" });
  expect(r.status === 201 || r.status === 200, `interaksi ${r.status}`);
});

await step("B4: safety-check interaksi per zat + item tanpa data → unchecked", async () => {
  if (!ctx.b4) return { skip: "master B4 tidak dibuat" };
  const { i1, i2, i3 } = ctx.b4;
  const r = await http(EDGE, "/api/v1/pharmacy/safety-check", { method: "POST", cookie: ctx.admin, body: { item_ids: [i1, i2, i3] } });
  expect(r.status === 200, `status ${r.status}`);
  expect(r.json.warnings.some((w) => w.kind === "interaction" && [i1, i2].includes(w.item_id)), "peringatan interaksi zat tidak ada");
  expect(r.json.unchecked.some((u) => u.item_id === i3), "item tanpa kandungan tidak ditandai unchecked");
});

await step("B4: safety-check dosis maksimum per kali/per hari", async () => {
  if (!ctx.b4) return { skip: "master B4 tidak dibuat" };
  const { i1 } = ctx.b4;
  const body = { item_ids: [i1], doses: [{ item_id: i1, dose_units: 2, times_per_day: 3 }] };
  const r = await http(EDGE, "/api/v1/pharmacy/safety-check", { method: "POST", cookie: ctx.admin, body });
  expect(r.status === 200, `status ${r.status}`);
  expect(r.json.warnings.some((w) => w.kind === "max_dose" && w.item_id === i1), "peringatan dosis maksimum tidak ada");
  const ok = await http(EDGE, "/api/v1/pharmacy/safety-check", { method: "POST", cookie: ctx.admin, body: { item_ids: [i1], doses: [{ item_id: i1, dose_units: 1, times_per_day: 2 }] } });
  expect(ok.status === 200 && !ok.json.warnings.some((w) => w.kind === "max_dose"), "dosis dalam batas tetap diberi peringatan");
});

await step("logout → sesi mati", async () => {
  const cookies = [ctx.staff, ctx.admin].filter(Boolean);
  expect(cookies.length, "tanpa sesi");
  for (const cookie of cookies) {
    const out = await http(EDGE, "/auth/logout", { method: "POST", cookie });
    expect(out.status === 204, `logout ${out.status}`);
    const me = await http(EDGE, "/auth/me", { cookie });
    expect(me.status === 401, `me setelah logout ${me.status}`);
  }
});

console.log(`\nPASS ${counts.PASS}  FAIL ${counts.FAIL}  SKIP ${counts.SKIP}`);
process.exit(counts.FAIL ? 1 : 0);
