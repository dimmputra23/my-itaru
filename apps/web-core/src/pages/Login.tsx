import { type FormEvent, useState } from "react";
import { Navigate } from "react-router-dom";
import { Button, ErrorBanner, Field, Input } from "../components/ui";
import { ApiFailure } from "../lib/api";
import { useAuth } from "../lib/auth";

export function LoginPage() {
  const { state, login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiFailure | null>(null);

  if (state.status === "authenticated") return <Navigate to="/dashboard" replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError(err instanceof ApiFailure ? err : new ApiFailure(0, "UNKNOWN", "Login gagal."));
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-navy p-4">
      <form onSubmit={submit} className="flex w-full max-w-sm flex-col gap-4 rounded-2xl bg-white p-6 shadow-xl">
        <div>
          <h1 className="text-xl font-extrabold text-navy">
            <span className="rounded-lg bg-gold px-2 py-0.5">MY</span>ITARU
          </h1>
          <p className="mt-1 text-sm text-slate-500">Masuk dengan akun staf fasilitas.</p>
        </div>
        {state.status === "unavailable" && <ErrorBanner error={state.error} />}
        <ErrorBanner error={error} />
        <Field label="Username">
          <Input autoComplete="username" required value={username} onChange={(e) => setUsername(e.target.value)} />
        </Field>
        <Field label="Kata sandi">
          <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <Button type="submit" disabled={busy || !username || !password}>
          {busy ? "Memproses…" : "Masuk"}
        </Button>
      </form>
    </div>
  );
}
