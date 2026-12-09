import { ArrowLeft, ChevronDown, Home, Layers, LayoutGrid, LogOut } from "lucide-react";
import { createContext, type ReactNode, useContext, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { MODULES, type ModuleDef } from "../lib/modules";

export type Crumb = { label: string; to?: string };

// ModuleLayout melaporkan tab aktif (yang lolos izin) agar breadcrumb tidak memakai ?tab mentah.
const ActiveTab = createContext<(tab: string | null) => void>(() => {});
export const useReportActiveTab = (tab: string | null) => {
  const report = useContext(ActiveTab);
  useEffect(() => {
    report(tab);
    return () => report(null);
  }, [report, tab]);
};

/** Modul yang boleh dibuka akun ini (izin UI hanya menyembunyikan; server tetap memutuskan). */
export function useVisibleModules(): ModuleDef[] {
  const { can } = useAuth();
  return MODULES.filter((m) => m.permissions.length === 0 || can(...m.permissions));
}

function ModuleDirectory() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const modules = useVisibleModules();
  const categories = [...new Set(modules.map((m) => m.category))];
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => ref.current?.contains(e.target as Node) || setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  return (
    <div className="relative hidden shrink-0 md:block" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className={`flex items-center gap-2 whitespace-nowrap rounded-xl border px-3.5 py-1.5 text-xs font-semibold shadow-sm transition-all ${
          open ? "border-gold-light bg-gradient-to-r from-[#173A63] to-[#1B4677] text-white" : "border-white/10 bg-white/[0.04] text-slate-200 hover:border-gold/40 hover:bg-white/[0.08] hover:text-white"
        }`}
      >
        <Layers className="h-3.5 w-3.5 text-gold-light" />
        Direktori Modul
        <ChevronDown className={`h-3.5 w-3.5 text-slate-400 transition-transform ${open ? "rotate-180 text-gold-light" : ""}`} />
      </button>
      {open && (
        <div className="absolute top-full left-0 z-50 mt-3 w-[720px] max-w-[90vw] overflow-hidden rounded-2xl border border-gold/30 bg-[#0A1627]/98 shadow-[0_20px_60px_rgba(0,0,0,0.8)] backdrop-blur-2xl">
          <div className="border-b border-white/10 bg-white/[0.02] p-4">
            <h3 className="text-xs font-bold tracking-wider text-white uppercase">Direktori Layanan & Modul</h3>
            <p className="text-[11px] text-slate-400">Pilih departemen klinis, penunjang, atau modul manajemen</p>
          </div>
          <div className="grid max-h-[60vh] gap-4 overflow-y-auto p-4 sm:grid-cols-2">
            {categories.map((cat) => (
              <div key={cat}>
                <div className="mb-1.5 px-2 text-[10px] font-bold tracking-widest text-gold-light/80 uppercase">{cat}</div>
                {modules
                  .filter((m) => m.category === cat)
                  .map((m) => (
                    <Link key={m.id} to={m.path} onClick={() => setOpen(false)} className="flex items-center gap-2.5 rounded-xl px-2 py-1.5 text-xs font-semibold text-slate-200 hover:bg-white/[0.06] hover:text-white">
                      <m.icon className="h-4 w-4 shrink-0 text-slate-400" />
                      {m.label}
                    </Link>
                  ))}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/** Navbar navy + breadcrumb, mengikuti TopNavbar/ModuleLayout aplikasi lama (db-inti). */
export function AppShell({ crumbs, children }: { crumbs: Crumb[]; children: ReactNode }) {
  const { state, logout } = useAuth();
  const user = state.status === "authenticated" ? state.user : null;
  const { pathname } = useLocation();
  const [tab, setTab] = useState<string | null>(null);
  const navigate = useNavigate();
  const module = MODULES.find((m) => pathname === m.path || pathname.startsWith(`${m.path}/`));
  const isDashboard = pathname === "/dashboard";

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-50 border-b border-gold/25 bg-[#08121E]/95 shadow-[0_10px_35px_rgba(0,0,0,0.5)] backdrop-blur-xl">
        <div className="h-[1.5px] w-full bg-gradient-to-r from-transparent via-gold-light/70 to-transparent" />
        <div className="mx-auto flex h-[66px] max-w-[1700px] items-center justify-between gap-3 px-4 sm:px-6">
          <div className="flex shrink-0 items-center gap-4">
            <Link to="/dashboard" className="group flex items-center gap-3" title="Kembali ke Dashboard Utama">
              <span className="relative">
                <span className="absolute -inset-1 rounded-2xl bg-gradient-to-r from-gold/30 to-cyan-500/20 opacity-70 blur-md group-hover:opacity-100" />
                <span className="relative flex h-10 w-10 items-center justify-center rounded-xl border border-gold/40 bg-navy text-sm font-black text-gold-light shadow-lg">MY</span>
              </span>
              <span className="hidden sm:block">
                <span className="block bg-gradient-to-r from-white via-slate-100 to-gold-light bg-clip-text text-base leading-tight font-black tracking-tight text-transparent">MYITARU</span>
                <span className="block max-w-[200px] truncate text-[10px] font-medium tracking-widest text-slate-400 uppercase">MYITARU SIMK · SIMRS</span>
              </span>
            </Link>
            <ModuleDirectory />
          </div>
          <nav className="hidden flex-1 justify-center lg:flex">
            <Link
              to="/dashboard"
              className={`flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold ${
                isDashboard ? "border border-gold/40 bg-gradient-to-r from-[#183F6D] to-[#123157] text-white shadow-sm" : "text-slate-300 hover:bg-white/[0.05] hover:text-white"
              }`}
            >
              <LayoutGrid className={`h-3.5 w-3.5 ${isDashboard ? "text-gold-light" : "text-slate-400"}`} /> Dashboard
            </Link>
          </nav>
          {user && (
            <div className="flex shrink-0 items-center gap-2.5">
              <div className="flex items-center gap-2.5 rounded-xl border border-white/10 bg-white/[0.06] py-1.5 pr-3 pl-1.5">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg border border-sky-400/30 bg-[#16417C] text-xs font-bold text-white">{user.full_name.charAt(0).toUpperCase()}</span>
                <span className="hidden text-left leading-tight sm:block">
                  <span className="block text-xs font-bold text-white">{user.full_name}</span>
                  <span className="block text-[10px] text-slate-400">{user.role}</span>
                </span>
              </div>
              <button
                type="button"
                onClick={() => void logout()}
                className="flex items-center gap-1 rounded-xl border border-white/10 bg-white/[0.04] p-2 text-slate-300 hover:bg-white/[0.08] hover:text-white"
                title="Keluar"
              >
                <LogOut className="h-4 w-4" />
                <span className="sr-only">Keluar</span>
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto flex max-w-[1700px] flex-col gap-4 px-3 pt-4 pb-10 sm:px-5 lg:px-6">
        {!isDashboard && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-3 shadow-xs backdrop-blur-md">
            <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-2 text-xs sm:text-sm">
              <Link to="/dashboard" className="flex items-center gap-1.5 rounded-lg px-2 py-1 font-bold text-blue-600 hover:bg-slate-100 hover:text-blue-700">
                <Home className="h-4 w-4" /> Dashboard
              </Link>
              {module && (
                <>
                  <span className="text-slate-400">/</span>
                  <span className="font-medium text-slate-600">{module.category}</span>
                </>
              )}
              {crumbs.map((c, i) => (
                <span key={c.label} className="flex items-center gap-2">
                  <span className="text-slate-400">/</span>
                  {c.to ? (
                    <Link to={c.to} className="font-medium text-slate-600 hover:text-slate-900">
                      {c.label}
                    </Link>
                  ) : (
                    <span className="rounded-md border border-slate-200 bg-slate-100 px-2 py-0.5 font-bold text-slate-900">{c.label}</span>
                  )}
                  {i === crumbs.length - 1 && tab && (
                    <>
                      <span className="text-slate-400">/</span>
                      <span className="rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 font-semibold text-blue-700">{tab}</span>
                    </>
                  )}
                </span>
              ))}
            </nav>
            <button
              type="button"
              onClick={() => navigate("/dashboard")}
              className="flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-100 px-3.5 py-1.5 text-xs font-bold text-slate-700 shadow-xs hover:bg-slate-200"
            >
              <ArrowLeft className="h-3.5 w-3.5" /> Kembali
            </button>
          </div>
        )}
        <ActiveTab.Provider value={setTab}>{children}</ActiveTab.Provider>
      </main>
    </div>
  );
}
