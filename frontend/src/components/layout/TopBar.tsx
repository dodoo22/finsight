"use client";

import { Moon, Sun } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn, EXPO } from "@/components/ui";
import { useAppearance, useCompare, useMeta } from "@/lib/providers";

const NAV = [
  { href: "/", label: "總覽" },
  { href: "/strategies", label: "我的策略" },
  { href: "/builder", label: "AI 策略建立" },
  { href: "/explore", label: "企業探索" },
  { href: "/analysis", label: "財報分析" },
  { href: "/compare", label: "企業比較" },
  { href: "/pnl", label: "損益試算" },
  { href: "/watchlist", label: "收藏" },
  { href: "/history", label: "分析紀錄" },
  { href: "/settings", label: "設定" },
];

function Logo() {
  return (
    <svg viewBox="0 0 24 24" className="h-[22px] w-[22px]" aria-hidden="true">
      <path d="M4 20V11h3.6v9zm6.2 0V6h3.6v14zm6.2 0V3H20v17z" fill="currentColor" />
    </svg>
  );
}

/** Page tabs: the dark pill slides between pages (shared layout animation). */
function NavPills({ id }: { id: string }) {
  const pathname = usePathname();
  const { codes } = useCompare();
  return (
    <nav aria-label="主選單" className="noscroll min-w-0 max-w-full overflow-x-auto rounded-full bg-glass shadow-[inset_0_0_0_1px_var(--color-rim)]">
      <div className="flex w-max gap-0.5 p-1">
        {NAV.map(({ href, label }) => {
          const on = href === "/" ? pathname === "/" : pathname.startsWith(href) || (href === "/strategies" && pathname.startsWith("/strategies"));
          return (
            <Link key={href} href={href} aria-current={on ? "page" : undefined}
              className={cn("relative inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-4 py-2 text-[14.5px] font-semibold transition-colors",
                on ? "text-on-pill" : "text-ink-2 hover:bg-well hover:text-ink")}>
              {on && <motion.span layoutId={`nav-pill-${id}`} className="absolute inset-0 rounded-full bg-pill" transition={{ duration: 0.55, ease: EXPO }} />}
              <span className="relative z-[1]">{label}</span>
              {href === "/compare" && codes.length > 0 && (
                <span className={cn("relative z-[1] min-w-5 rounded-full px-1.5 text-center text-[12px] font-bold leading-4",
                  on ? "bg-white/20" : "bg-well text-ink")}>{codes.length}</span>
              )}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}

function DataChips() {
  const { dataset, error } = useMeta();
  if (error) return <span className="rounded-full bg-bad-soft px-3 py-1.5 text-xs font-semibold text-bad-ink">後端未連線</span>;
  if (!dataset) return <span className="text-xs text-ink-3">連線中…</span>;
  const source = dataset.is_simulated ? "模擬資料" : dataset.source === "finmind" ? "FinMind 真實資料" : "真實資料";
  return (
    <div className="hidden items-center gap-1.5 text-xs font-semibold xl:flex">
      <Link href="/settings" title="切換資料來源"
        className={cn("rounded-full px-3 py-1.5", dataset.is_simulated ? "bg-warn-soft text-warn-ink" : "bg-glass-2 text-ink shadow-[inset_0_0_0_1px_var(--color-line)]")}>
        {source}・FY{dataset.latest_annual}・{dataset.latest_quarter}
      </Link>
      <span title={dataset.ai.enabled ? "已啟用 Claude" : "未設定 API Key，使用關鍵字規則解析"}
        className={cn("rounded-full px-3 py-1.5", dataset.ai.enabled ? "bg-good-soft text-good-ink" : "bg-well text-ink-2")}>
        {dataset.ai.enabled ? "AI：Claude" : "AI：示範模式"}
      </span>
    </div>
  );
}

function ThemeToggle() {
  const { theme, setTheme } = useAppearance();
  const dark = theme === "dark";
  return (
    <button type="button" onClick={() => setTheme(dark ? "light" : "dark")} aria-label={dark ? "切換為淺色" : "切換為深色"}
      className="grid h-10 w-10 place-items-center rounded-full bg-glass-2 text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] transition-colors hover:bg-glass-3">
      <motion.span key={theme} initial={{ rotate: -90, opacity: 0 }} animate={{ rotate: 0, opacity: 1 }} transition={{ duration: 0.5, ease: EXPO }}>
        {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      </motion.span>
    </button>
  );
}

export function TopBar() {
  return (
    <header className="relative z-20 px-4 pt-4 lg:px-6">
      <div className="flex items-center gap-3">
        <Link href="/" className="flex shrink-0 items-center gap-2 text-ink">
          <span className="grid h-10 w-10 place-items-center rounded-full bg-pill text-on-pill"><Logo /></span>
          <span className="hidden text-[15px] font-bold tracking-[-0.01em] sm:inline">FinSight</span>
        </Link>
        <div className="hidden min-w-0 flex-1 justify-center lg:flex"><NavPills id="wide" /></div>
        <div className="ml-auto flex shrink-0 items-center gap-2 lg:ml-0">
          <DataChips />
          <ThemeToggle />
        </div>
      </div>
      <div className="mt-3 lg:hidden"><NavPills id="narrow" /></div>
    </header>
  );
}
