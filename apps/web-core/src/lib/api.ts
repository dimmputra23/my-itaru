import { type ApiError, createApiClient } from "@myitaru/api-client";

// baseUrl absolut (origin sendiri) agar Request valid juga di luar browser; fetch dibaca saat dipanggil.
export const api = createApiClient({
  baseUrl: globalThis.location?.origin ?? "",
  fetch: (request: Request) => globalThis.fetch(request),
});

/** Kegagalan API apa adanya (kode + pesan server); tidak pernah diganti status sukses palsu. */
export class ApiFailure extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly fields: string[] = [],
  ) {
    super(message);
  }
}

type Result<T> = { data?: T; error?: unknown; response: Response };

export async function unwrap<T>(call: Promise<Result<T>>): Promise<T> {
  let res: Result<T>;
  try {
    res = await call;
  } catch {
    throw new ApiFailure(0, "NETWORK_ERROR", "Server tidak dapat dihubungi. Periksa jaringan intranet.");
  }
  const { status, ok } = res.response;
  if (!ok || res.error !== undefined) {
    const body = (res.error as Partial<ApiError> | undefined)?.error;
    if (!body && (status === 502 || status === 504)) {
      // Proxy/edge tidak menjawab: sebut apa adanya, jangan dianggap data kosong.
      throw new ApiFailure(status, "EDGE_UNAVAILABLE", "Server MYITARU (security-edge) tidak dapat dihubungi.");
    }
    throw new ApiFailure(
      status,
      body?.code ?? `HTTP_${status}`,
      body?.message ?? `Permintaan gagal (HTTP ${status}).`,
      body?.fields ?? [],
    );
  }
  return res.data as T;
}
