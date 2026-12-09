import { ChevronLeft, ChevronRight, type LucideIcon, ShieldAlert } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useReportActiveTab } from "./AppShell";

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
  useReportActiveTab(active || null);

  return (
    <div className="flex w-full flex-col items-start gap-4 lg:flex-row">
      <div className="flex w-full gap-2 overflow-x-auto rounded-2xl border border-slate-200 bg-white p-2 shadow-xs lg:hidden">
        {tabs.map((t) => (
          <TabButton key={t.label} tab={t} active={t.label === active} onClick={() => select(t.label)} />
        ))}
      </div>
      <aside
        className={`sticky top-20 z-30 hidden shrink-0 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm transition-all duration-300 lg:flex ${
          collapsed ? "w-20" : "w-72"
        }`}
      >
        <div className={`flex items-center border-b border-slate-200 bg-slate-50/80 p-3.5 ${collapsed ? "justify-center" : "justify-between"}`}>
          <div className="flex items-center gap-3 overflow-hidden">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border border-blue-200 bg-blue-50 text-blue-600 shadow-inner">
              <Icon className="h-6 w-6" />
            </div>
            {!collapsed && (
              <div className="overflow-hidden">
                <h2 className="truncate text-sm leading-tight font-bold sm:text-base">{title}</h2>
                <div className="mt-1 flex w-fit items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 text-[10px] font-bold text-blue-700">
                  <ShieldAlert className="h-3 w-3 shrink-0 text-blue-500" />
                  <span className="truncate">{category}</span>
                </div>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => setCollapsed(!collapsed)}
            className="rounded-xl p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
            title={collapsed ? "Perluas navigasi" : "Sempitkan navigasi"}
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>
        <nav className={`flex max-h-[calc(100vh-250px)] flex-col gap-1 overflow-y-auto ${collapsed ? "p-2" : "p-3"}`}>
          {!collapsed && <div className="px-2.5 pt-1 pb-0.5 text-[10px] font-bold tracking-widest text-slate-400 uppercase">Menu Modul</div>}
          {tabs.map((t) => (
            <TabButton key={t.label} tab={t} active={t.label === active} collapsed={collapsed} side onClick={() => select(t.label)} />
          ))}
        </nav>
        {!collapsed && (
          <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50/50 p-3 text-[11px] text-slate-500">
            <span className="flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-emerald-500" /> MYITARU SIMK
            </span>
          </div>
        )}
      </aside>
      <section className="w-full min-w-0 flex-1">{children(active)}</section>
    </div>
  );
}

function TabButton({ tab, active, collapsed, side, onClick }: { tab: ModuleTab; active: boolean; collapsed?: boolean; side?: boolean; onClick: () => void }) {
  const Icon = tab.icon;
  if (!side) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-current={active ? "page" : undefined}
        className={`flex shrink-0 items-center gap-2 whitespace-nowrap rounded-xl px-3 py-2 text-xs font-bold transition-all ${
          active ? "bg-blue-600 text-white shadow-md shadow-blue-500/30" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
        }`}
      >
        <Icon className="h-3.5 w-3.5 shrink-0" />
        <span>{tab.label}</span>
      </button>
    );
  }
  return (
    <button
      type="button"
      onClick={onClick}
      aria-current={active ? "page" : undefined}
      title={tab.label}
      className={`group relative flex w-full items-center gap-3 rounded-xl text-xs font-semibold transition-all ${collapsed ? "justify-center p-2" : "px-2.5 py-2"} ${
        active ? "border border-blue-200 bg-blue-50 font-bold text-blue-700 shadow-xs" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
      }`}
    >
      {active && !collapsed && <span className="absolute top-1/2 left-0 h-6 w-1.5 -translate-y-1/2 rounded-r-full bg-blue-500" />}
      <span
        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl transition-all ${
          active ? "bg-blue-600 text-white shadow-md shadow-blue-600/30" : "border border-slate-200 bg-slate-100 text-slate-500 group-hover:text-blue-600"
        }`}
      >
        <Icon className="h-4 w-4" />
      </span>
      {!collapsed && (
        <>
          <span className="flex-1 truncate text-left leading-snug">{tab.label}</span>
          <ChevronRight className={`ml-auto h-3 w-3 ${active ? "text-blue-600" : "opacity-20 group-hover:opacity-70"}`} />
        </>
      )}
    </button>
  );
}
