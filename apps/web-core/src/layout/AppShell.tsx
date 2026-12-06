import { Home, LogOut } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../lib/auth";

export type Crumb = { label: string; to?: string };

/** Navbar atas + breadcrumb, mengikuti tata letak operasional aplikasi lama. */
export function AppShell({ crumbs, children }: { crumbs: Crumb[]; children: ReactNode }) {
  const { state, logout } = useAuth();
  const user = state.status === "authenticated" ? state.user : null;
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 bg-navy text-white shadow">
        <div className="mx-auto flex max-w-[1700px] items-center justify-between px-4 py-3">
          <Link to="/dashboard" className="flex items-center gap-2 font-extrabold tracking-wide">
            <span className="rounded-lg bg-gold px-2 py-0.5 text-navy">MY</span>ITARU
            <span className="hidden text-xs font-medium text-slate-300 sm:inline">SIMRS</span>
          </Link>
          {user && (
            <div className="flex items-center gap-3 text-sm">
              <div className="text-right leading-tight">
                <div className="font-semibold">{user.full_name}</div>
                <div className="text-xs text-gold">{user.role}</div>
              </div>
              <button
                type="button"
                onClick={() => void logout()}
                className="flex items-center gap-1 rounded-lg px-2 py-1.5 text-slate-200 hover:bg-white/10"
                title="Keluar"
              >
                <LogOut className="h-4 w-4" />
                <span className="hidden sm:inline">Keluar</span>
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto flex max-w-[1700px] flex-col gap-4 px-3 pt-4 pb-10 sm:px-5 lg:px-6">
        <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200 bg-white p-3 text-sm shadow-xs">
          <Link to="/dashboard" className="flex items-center gap-1.5 font-bold text-blue-700 hover:text-blue-800">
            <Home className="h-4 w-4" /> Dashboard
          </Link>
          {crumbs.map((c) => (
            <span key={c.label} className="flex items-center gap-2">
              <span className="text-slate-400">/</span>
              {c.to ? (
                <Link to={c.to} className="font-medium text-slate-600 hover:text-slate-900">
                  {c.label}
                </Link>
              ) : (
                <span className="rounded-md border border-slate-200 bg-slate-100 px-2 py-0.5 font-bold text-slate-900">{c.label}</span>
              )}
            </span>
          ))}
        </nav>
        {children}
      </main>
    </div>
  );
}
