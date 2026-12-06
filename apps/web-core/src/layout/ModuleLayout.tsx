import { ChevronLeft, ChevronRight, type LucideIcon } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useSearchParams } from "react-router-dom";

export type ModuleTab = { label: string; icon: LucideIcon };

/** Sidebar modul + tab `?tab=` seperti ModuleLayout lama; di layar kecil jadi tab horizontal. */
export function ModuleLayout({
  title,
  category,
  icon: Icon,
  tabs,
  children,
}: {
  title: string;
  category: string;
  icon: LucideIcon;
  tabs: ModuleTab[];
  children: (activeTab: string) => ReactNode;
}) {
  const [params, setParams] = useSearchParams();
  const [collapsed, setCollapsed] = useState(false);
  const requested = params.get("tab");
  const active = tabs.find((t) => t.label === requested)?.label ?? tabs[0]?.label ?? "";
  const select = (label: string) => setParams({ tab: label });

  return (
    <div className="flex w-full flex-col items-start gap-4 lg:flex-row">
      <div className="flex w-full gap-2 overflow-x-auto rounded-2xl border border-slate-200 bg-white p-2 lg:hidden">
        {tabs.map((t) => (
          <TabButton key={t.label} tab={t} active={t.label === active} onClick={() => select(t.label)} />
        ))}
      </div>
      <aside
        className={`sticky top-20 hidden shrink-0 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm transition-all lg:flex ${
          collapsed ? "w-20" : "w-72"
        }`}
      >
        <div className={`flex items-center border-b border-slate-200 bg-slate-50 p-3.5 ${collapsed ? "justify-center" : "justify-between"}`}>
          <div className="flex items-center gap-3 overflow-hidden">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-gold/40 bg-navy text-gold">
              <Icon className="h-5 w-5" />
            </div>
            {!collapsed && (
              <div className="overflow-hidden">
                <h2 className="truncate text-sm font-bold leading-tight">{title}</h2>
                <span className="text-[11px] font-semibold text-slate-500">{category}</span>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => setCollapsed(!collapsed)}
            className="rounded-xl p-1.5 text-slate-500 hover:bg-slate-100"
            title={collapsed ? "Perluas navigasi" : "Sempitkan navigasi"}
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>
        <nav className="flex flex-col gap-1 p-2">
          {tabs.map((t) => (
            <TabButton key={t.label} tab={t} active={t.label === active} collapsed={collapsed} onClick={() => select(t.label)} />
          ))}
        </nav>
      </aside>
      <section className="w-full min-w-0 flex-1">{children(active)}</section>
    </div>
  );
}

function TabButton({ tab, active, collapsed, onClick }: { tab: ModuleTab; active: boolean; collapsed?: boolean; onClick: () => void }) {
  const Icon = tab.icon;
  return (
    <button
      type="button"
      onClick={onClick}
      aria-current={active ? "page" : undefined}
      title={tab.label}
      className={`flex shrink-0 items-center gap-2 whitespace-nowrap rounded-xl px-3 py-2 text-sm font-semibold transition-colors ${
        active ? "bg-navy text-white shadow" : "text-slate-700 hover:bg-slate-100"
      } ${collapsed ? "justify-center" : ""}`}
    >
      <Icon className={`h-4 w-4 shrink-0 ${active ? "text-gold" : ""}`} />
      {!collapsed && <span>{tab.label}</span>}
    </button>
  );
}
