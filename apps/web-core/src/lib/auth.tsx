import type { Schemas } from "@myitaru/api-client";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { ApiFailure, api, unwrap } from "./api";

type Profile = Schemas["StaffProfile"];

type AuthState =
  | { status: "loading" }
  | { status: "anonymous" }
  | { status: "unavailable"; error: ApiFailure }
  | { status: "authenticated"; user: Profile; permissions: ReadonlySet<string> };

type AuthContextValue = {
  state: AuthState;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
  can: (...permissions: string[]) => boolean;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: "loading" });

  const refresh = useCallback(async () => {
    try {
      const me = await unwrap(api.GET("/auth/me"));
      setState({ status: "authenticated", user: me.user, permissions: new Set(me.permissions) });
    } catch (e) {
      const err = e instanceof ApiFailure ? e : new ApiFailure(0, "UNKNOWN", "Kesalahan tak dikenal.");
      setState(err.status === 401 ? { status: "anonymous" } : { status: "unavailable", error: err });
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const login = useCallback(
    async (username: string, password: string) => {
      await unwrap(api.POST("/auth/login", { body: { username, password } }));
      await refresh();
    },
    [refresh],
  );

  const logout = useCallback(async () => {
    try {
      await unwrap(api.POST("/auth/logout"));
    } finally {
      setState({ status: "anonymous" });
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      state,
      login,
      logout,
      refresh,
      can: (...perms) => state.status === "authenticated" && perms.some((p) => state.permissions.has(p)),
    }),
    [state, login, logout, refresh],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth di luar AuthProvider");
  return ctx;
}
