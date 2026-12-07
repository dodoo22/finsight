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

/** Page tabs: quiet text links; a hairline underline slides to the current page. */
function NavPills({ id }: { id: string }) {
  const pathname = usePathname();
  const { codes } = useCompare();
  return (
    <nav aria-label="主選單" className="noscroll min-w-0 max-w-full overflow-x-auto">
      <div className="flex w-max gap-1">
        {NAV.map(({ href, label }) => {
          const on = href === "/" ? pathname === "/" : pathname.startsWith(href) || (href === "/strategies" && pathname.startsWith("/strategies"));
          return (
            <Link key={href} href={href} aria-current={on ? "page" : undefined}
              className={cn("relative inline-flex items-center gap-1.5 whitespace-nowrap px-3 py-2.5 text-[14px] tracking-[0.02em] transition-colors",
                on ? "font-medium text-ink" : "text-ink-3 hover:text-ink")}>
              {on && <motion.span layoutId={`nav-line-${id}`} className="absolute inset-x-3 bottom-0 h-[1.5px] bg-ink" transition={{ duration: 0.5, ease: EXPO }} />}
              <span className="relative z-[1]">{label}</span>
              {href === "/compare" && codes.length > 0 && (
                <span className="relative z-[1] min-w-5 rounded-md bg-pill px-1.5 text-center text-[11.5px] font-medium leading-[18px] text-on-pill">{codes.length}</span>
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
  if (error) return <span className="rounded-md bg-bad-soft px-2.5 py-1 text-xs font-medium text-bad-ink">後端未連線</span>;
  if (!dataset) return <span className="text-xs text-ink-3">連線中…</span>;
  const source = dataset.is_simulated ? "模擬資料" : dataset.source === "finmind" ? "FinMind 真實資料" : "真實資料";
  return (
    <div className="hidden items-center gap-1.5 text-xs font-medium xl:flex">
      <Link href="/settings" title="切換資料來源"
        className={cn("rounded-md px-2.5 py-1", dataset.is_simulated ? "bg-warn-soft text-warn-ink" : "bg-glass-2 text-ink shadow-[inset_0_0_0_1px_var(--color-line)]")}>
        {source}・FY{dataset.latest_annual}・{dataset.latest_quarter}
      </Link>
      <span title={dataset.ai.enabled ? "已啟用 Claude" : "未設定 API Key，使用關鍵字規則解析"}
        className={cn("rounded-md px-2.5 py-1", dataset.ai.enabled ? "bg-good-soft text-good-ink" : "bg-well text-ink-2")}>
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
      className="grid h-9 w-9 place-items-center rounded-lg bg-glass-2 text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] transition-colors hover:bg-glass-3">
      <motion.span key={theme} initial={{ rotate: -90, opacity: 0 }} animate={{ rotate: 0, opacity: 1 }} transition={{ duration: 0.5, ease: EXPO }}>
        {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      </motion.span>
    </button>
  );
}

export function TopBar() {
  return (
    <header className="relative z-20 border-b border-line bg-glass-3 px-4 py-2 backdrop-blur lg:px-6">
      <div className="flex items-center gap-3">
        <Link href="/" className="flex shrink-0 items-center gap-2 text-ink">
          <span className="grid h-9 w-9 place-items-center rounded-lg bg-pill text-on-pill"><Logo /></span>
          <span className="font-display hidden text-[19px] tracking-[0.005em] sm:inline">FinSight</span>
        </Link>
        <div className="hidden min-w-0 flex-1 justify-center lg:flex"><NavPills id="wide" /></div>
        <div className="ml-auto flex shrink-0 items-center gap-2 lg:ml-0">
          <DataChips />
          <ThemeToggle />
        </div>
      </div>
      <div className="mt-1 lg:hidden"><NavPills id="narrow" /></div>
    </header>
  );
}
