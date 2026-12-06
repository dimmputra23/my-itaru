import { useCallback, useEffect, useState } from "react";
import { ApiFailure } from "./api";

/** Muat data sekali (dan ulang lewat `reload`); galat disimpan apa adanya. */
export function useLoad<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiFailure | null>(null);
  const reload = useCallback(async () => {
    setError(null);
    try {
      setData(await load());
    } catch (e) {
      setError(e instanceof ApiFailure ? e : new ApiFailure(0, "UNKNOWN", "Kesalahan tak dikenal."));
    }
  }, [load]);
  useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, reload, setError };
}

/** Jalankan aksi; kembalikan galat (atau null) agar UI menampilkannya. */
export async function attempt(action: () => Promise<unknown>): Promise<ApiFailure | null> {
  try {
    await action();
    return null;
  } catch (e) {
    return e instanceof ApiFailure ? e : new ApiFailure(0, "UNKNOWN", "Kesalahan tak dikenal.");
  }
}
