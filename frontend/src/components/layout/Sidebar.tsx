"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3, Bookmark, Building2, Columns3, FileSearch, History, LayoutDashboard, ListChecks, Settings, Sparkles,
} from "lucide-react";
import { cn } from "@/components/ui";
import { useCompare, useMeta } from "@/lib/providers";

const NAV = [
  { href: "/", label: "總覽 Dashboard", icon: LayoutDashboard },
  { href: "/strategies", label: "我的分析策略", icon: ListChecks },
  { href: "/builder", label: "AI 策略建立", icon: Sparkles },
  { href: "/explore", label: "企業探索", icon: Building2 },
  { href: "/analysis", label: "財報分析", icon: FileSearch },
  { href: "/compare", label: "企業比較", icon: Columns3 },
  { href: "/watchlist", label: "收藏清單", icon: Bookmark },
  { href: "/history", label: "分析紀錄", icon: History },
  { href: "/settings", label: "系統設定", icon: Settings },
];

export function Sidebar() {
  const pathname = usePathname();
  const { dataset, error } = useMeta();
  const { codes } = useCompare();
  return (
    <aside className="flex h-full w-56 shrink-0 flex-col border-r border-line bg-surface">
      <div className="flex h-12 items-center gap-2 border-b border-line px-4">
        <BarChart3 className="h-4 w-4 text-accent" />
        <span className="text-[13px] font-semibold tracking-tight">FinSight 財報決策</span>
      </div>
      <nav className="flex-1 space-y-0.5 p-2">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
          return (
            <Link key={href} href={href}
              className={cn("flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px]",
                active ? "bg-accent-soft font-medium text-accent" : "text-ink-2 hover:bg-page hover:text-ink")}>
              <Icon className="h-4 w-4" />
              <span className="flex-1">{label}</span>
              {href === "/compare" && codes.length > 0 && (
                <span className="rounded bg-accent px-1.5 text-[10px] font-semibold text-white">{codes.length}</span>
              )}
            </Link>
          );
        })}
      </nav>
      <div className="space-y-1.5 border-t border-line p-3 text-[11px] text-ink-3">
        {error ? (
          <p className="text-bad-ink">{error}</p>
        ) : dataset ? (
          <>
            <div className="flex items-center justify-between">
              <span>資料</span>
              <span className={cn("font-medium", dataset.is_simulated ? "text-warn-ink" : "text-ink-2")}>
                {dataset.is_simulated ? "模擬資料" : dataset.source === "finmind" ? "FinMind 真實資料" : "真實資料"}
              </span>
            </div>
            <div className="flex items-center justify-between"><span>最新年度</span><span className="text-ink-2">FY{dataset.latest_annual}</span></div>
            <div className="flex items-center justify-between"><span>最新季度</span><span className="text-ink-2">{dataset.latest_quarter}</span></div>
            <div className="flex items-center justify-between">
              <span>AI 解析</span>
              <span className={cn("font-medium", dataset.ai.enabled ? "text-good-ink" : "text-ink-2")}>
                {dataset.ai.enabled ? "Claude" : "示範模式"}
              </span>
            </div>
          </>
        ) : <p>連線中…</p>}
      </div>
    </aside>
  );
}
