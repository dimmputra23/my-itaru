import { Link } from "react-router-dom";
import { AppShell } from "../layout/AppShell";
import { useAuth } from "../lib/auth";
import { MODULES } from "../lib/modules";

export function DashboardPage() {
  const { can } = useAuth();
  const visible = MODULES.filter((m) => m.permissions.length === 0 || can(...m.permissions));
  return (
    <AppShell crumbs={[]}>
      {visible.length === 0 ? (
        <p className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          Akun Anda belum memiliki izin untuk modul yang tersedia. Hubungi Super Admin / IT RS.
        </p>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {visible.map((m) => (
            <Link
              key={m.id}
              to={m.path}
              className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs transition hover:border-gold hover:shadow"
            >
              <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-navy text-gold">
                <m.icon className="h-5 w-5" />
              </span>
              <span>
                <span className="block font-bold">{m.label}</span>
                <span className="text-xs text-slate-500">{m.category}</span>
              </span>
            </Link>
          ))}
        </div>
      )}
    </AppShell>
  );
}
