import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiFailure, api, unwrap } from "../src/lib/api";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

afterEach(() => vi.unstubAllGlobals());

describe("unwrap", () => {
  it("mengembalikan data saat sukses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(200, { user: { id: "u" }, permissions: ["a"] })));
    const me = await unwrap(api.GET("/auth/me"));
    expect(me.permissions).toEqual(["a"]);
  });

  it("meneruskan kode dan pesan server apa adanya", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(503, { error: { code: "NOT_CONFIGURED", message: "PHI belum dikonfigurasi." } })));
    const err = await unwrap(api.GET("/auth/me")).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiFailure);
    expect(err).toMatchObject({ status: 503, code: "NOT_CONFIGURED", message: "PHI belum dikonfigurasi." });
  });

  it("kegagalan jaringan menjadi NETWORK_ERROR, bukan sukses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("offline"))));
    await expect(unwrap(api.GET("/auth/me"))).rejects.toMatchObject({ code: "NETWORK_ERROR", status: 0 });
  });

  it("respons non-JSON tetap dilaporkan dengan status HTTP", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("teapot", { status: 418 })));
    await expect(unwrap(api.GET("/auth/me"))).rejects.toMatchObject({ code: "HTTP_418" });
    vi.stubGlobal("fetch", vi.fn(async () => new Response("bad gateway", { status: 502 })));
    await expect(unwrap(api.GET("/auth/me"))).rejects.toMatchObject({ code: "EDGE_UNAVAILABLE" });
  });
});
