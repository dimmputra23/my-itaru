import { Search, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AppShell, useVisibleModules } from "../layout/AppShell";

// Warna ikon per kategori, seperti kartu modul aplikasi lama.
const TONE: Record<string, string> = {
  Pelayanan: "from-blue-500 to-indigo-600",
  Penunjang: "from-emerald-500 to-teal-600",
  "Unit Khusus": "from-rose-500 to-pink-600",
  Manajemen: "from-amber-500 to-orange-600",
};

function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 30_000);
    return () => clearInterval(id);
  }, []);
  const pad = (n: number) => String(n).padStart(2, "0");
  return (
    <div className="mt-1 flex items-end gap-4">
      <div className="font-mono text-5xl font-extrabold tracking-tighter tabular-nums md:text-7xl">
        {pad(now.getHours())}
        <span className="text-amber-600">:</span>
        {pad(now.getMinutes())}
      </div>
      <div className="mb-2 flex flex-col gap-1 text-sm font-medium md:text-base">
        <span className="tracking-wide text-slate-800">{now.toLocaleDateString("id-ID", { weekday: "long" })}</span>
        <span className="text-xs text-slate-500 md:text-sm">{now.toLocaleDateString("id-ID", { day: "numeric", month: "long", year: "numeric" })}</span>
      </div>
    </div>
  );
}

export function DashboardPage() {
  const visible = useVisibleModules();
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const matching = visible.filter((m) => m.label.toLowerCase().includes(q) || m.category.toLowerCase().includes(q));
  const order = Object.keys(TONE);
  const categories = [...new Set(matching.map((m) => m.category))].sort((a, b) => (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99));

  return (
    <AppShell crumbs={[]}>
      <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
        <div className="absolute top-[-10%] left-[-10%] h-[40%] w-[40%] rounded-full bg-blue-500/10 blur-[120px]" />
        <div className="absolute right-[-10%] bottom-[-10%] h-[40%] w-[40%] rounded-full bg-amber-400/10 blur-[120px]" />
      </div>
      <section className="relative overflow-hidden rounded-3xl border border-slate-200/80 bg-white/95 p-6 shadow-sm backdrop-blur-2xl md:p-8">
        <div className="absolute top-0 left-0 h-[2px] w-full bg-gradient-to-r from-transparent via-gold/70 to-transparent" />
        <div className="mb-3 inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-[10px] font-bold tracking-widest text-amber-800 uppercase">
          <Sparkles className="h-3.5 w-3.5 text-amber-600" /> Sistem Informasi Rumah Sakit
        </div>
        <h1 className="text-2xl font-black tracking-tight md:text-3xl">Selamat Datang Di MY ITARU</h1>
        <Clock />
      </section>

      {visible.length === 0 ? (
        <p className="rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          Akun Anda belum memiliki izin untuk modul yang tersedia. Hubungi Super Admin / IT RS.
        </p>
      ) : (
        <>
          <div className="group relative mx-auto my-6 w-full max-w-3xl">
            <Search className="pointer-events-none absolute top-1/2 left-5 h-5 w-5 -translate-y-1/2 text-slate-400 group-focus-within:text-amber-600" />
            <input
              aria-label="Cari modul"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Cari modul atau layanan... (Contoh: Pendaftaran, Farmasi)"
              className="w-full rounded-full border border-slate-200 bg-white py-4 pr-6 pl-14 text-base shadow-sm transition-all placeholder:text-slate-400 focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10 focus:outline-none md:text-lg"
            />
          </div>
          <div className="space-y-12 pb-10">
            {categories.length === 0 && <p className="text-center text-sm text-slate-500">Tidak ada modul yang cocok.</p>}
            {categories.map((cat) => {
              const mods = matching.filter((m) => m.category === cat);
              return (
                <div key={cat} className="space-y-6">
                  <div className="flex items-center gap-4 border-b border-slate-200 px-2 pb-4">
                    <h2 className="text-xl font-bold tracking-tight md:text-2xl">{cat}</h2>
                    <span className="ml-2 rounded-full border border-slate-200 bg-slate-100 px-3 py-1 text-[10px] font-bold tracking-widest text-slate-600 uppercase">{mods.length} Modul</span>
                  </div>
                  <div className="grid grid-cols-2 gap-5 md:grid-cols-3 lg:grid-cols-4 lg:gap-6 xl:grid-cols-5">
                    {mods.map((m) => (
                      <Link
                        key={m.id}
                        to={m.path}
                        className="group relative flex min-h-[160px] flex-col justify-between overflow-hidden rounded-3xl border border-slate-200/90 bg-white p-6 text-left shadow-sm transition-all duration-300 hover:-translate-y-1.5 hover:border-blue-300 hover:bg-slate-50/90 hover:shadow-md"
                      >
                        <div className="pointer-events-none absolute top-0 right-0 h-32 w-32 rounded-bl-full bg-gradient-to-br from-blue-500/5 to-transparent opacity-0 transition-opacity duration-500 group-hover:opacity-100" />
                        <div className="relative z-10">
                          <div className={`mb-5 flex h-14 w-14 items-center justify-center rounded-2xl border border-white/20 bg-gradient-to-br text-white shadow-md transition-transform duration-300 group-hover:scale-110 group-hover:rotate-3 ${TONE[cat] ?? "from-slate-500 to-slate-700"}`}>
                            <m.icon className="h-6 w-6" />
                          </div>
                          <h3 className="line-clamp-2 text-base leading-snug font-bold group-hover:text-blue-700">{m.label}</h3>
                        </div>
                        <div className="relative z-10 mt-5 flex items-center justify-between text-xs text-slate-500 group-hover:text-blue-600">
                          <span className="font-medium tracking-wide">Buka modul</span>
                          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-slate-100 group-hover:bg-blue-100">→</span>
                        </div>
                      </Link>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </AppShell>
  );
}
