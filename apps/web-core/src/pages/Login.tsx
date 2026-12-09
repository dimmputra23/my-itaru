import { type FormEvent, useState } from "react";
import { Navigate } from "react-router-dom";
import { LogIn, ShieldCheck } from "lucide-react";
import { ErrorBanner } from "../components/ui";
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

  const label = "mb-1.5 block text-[11px] font-bold tracking-wider text-slate-700 uppercase";
  const input =
    "w-full rounded-full border border-slate-200 bg-white px-5 py-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10 focus:outline-none";
  return (
    <div className="flex min-h-screen flex-col items-center bg-slate-50 px-4 py-10">
      <div className="mb-3 inline-flex items-center gap-2 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700">
        <ShieldCheck className="h-3.5 w-3.5" /> Akses staf terverifikasi · RBAC MYITARU
      </div>
      <h1 className="text-center text-3xl font-black tracking-tight text-slate-900 md:text-4xl">
        Portal Sistem Inti <span className="text-blue-600">MYITARU</span>
      </h1>
      <p className="mt-2 text-center text-sm text-slate-500">Sistem Informasi Manajemen Klinik & Rumah Sakit Terintegrasi</p>
      <form onSubmit={submit} className="relative mt-8 flex w-full max-w-xl flex-col gap-5 overflow-hidden rounded-3xl border border-slate-200 bg-white p-6 shadow-xl md:p-8">
        <div className="absolute top-0 left-0 h-1.5 w-full bg-gradient-to-r from-navy via-blue-600 to-gold" />
        <div className="flex flex-col items-center gap-2 pt-2">
          <span className="rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1 font-mono text-[10px] font-bold tracking-widest text-amber-800 uppercase">Gerbang khusus: SIMK-INTI</span>
          <span className="flex h-14 w-14 items-center justify-center rounded-2xl border border-gold/40 bg-navy text-lg font-black text-gold-light shadow-lg">MY</span>
          <span className="text-lg font-black text-slate-900">MYITARU</span>
          <span className="text-xs text-blue-700">Masuk dengan akun staf fasilitas.</span>
        </div>
        {state.status === "unavailable" && <ErrorBanner error={state.error} />}
        <ErrorBanner error={error} />
        <div>
          <label htmlFor="login-username" className={label}>
            Username
          </label>
          <input id="login-username" className={input} placeholder="username staf" autoComplete="username" required value={username} onChange={(e) => setUsername(e.target.value)} />
        </div>
        <div>
          <label htmlFor="login-password" className={label}>
            Kata sandi
          </label>
          <input id="login-password" className={input} type="password" placeholder="Masukkan kata sandi" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <button
          type="submit"
          disabled={busy || !username || !password}
          className="flex items-center justify-center gap-2 rounded-full bg-gradient-to-r from-blue-600 to-indigo-600 px-4 py-3 text-sm font-bold text-white shadow-lg shadow-blue-600/25 transition-all hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <LogIn className="h-4 w-4" />
          {busy ? "Memproses…" : "Masuk"}
        </button>
      </form>
    </div>
  );
}
