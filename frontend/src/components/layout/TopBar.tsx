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
  { href: "/lab", label: "策略研究" },
  { href: "/pnl", label: "模擬交易" },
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
              className={cn("relative inline-flex items-center gap-1.5 whitespace-nowrap px-3 py-3 text-[13.5px] tracking-[0.01em] transition-colors",
                on ? "font-medium text-ink" : "text-ink-3 hover:text-ink")}>
              {on && <motion.span layoutId={`nav-line-${id}`} className="absolute bottom-0.5 left-1/2 h-[3px] w-5 -translate-x-1/2 rounded-full bg-accent" transition={{ duration: 0.5, ease: EXPO }} />}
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
    <div className="hidden items-center gap-4 text-[12.5px] text-ink-2 xl:flex">
      <Link href="/settings" title="切換資料來源" className={cn("inline-flex items-center gap-1.5 hover:text-ink", dataset.is_simulated && "rounded-md bg-warn-soft px-2 py-0.5 text-warn-ink")}>
        <span className={cn("h-1.5 w-1.5 rounded-full", dataset.is_simulated ? "bg-warn" : "bg-good")} />
        {source}・FY{dataset.latest_annual}・{dataset.latest_quarter}
      </Link>
      <span className="h-4 w-px bg-line-strong" />
      <span title={dataset.ai.enabled ? "已啟用 Claude" : "未設定 API Key，使用關鍵字規則解析"} className="inline-flex items-center gap-1.5">
        <span className={cn("h-1.5 w-1.5 rounded-full", dataset.ai.enabled ? "bg-accent" : "bg-ink-3")} />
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
      className="grid h-8 w-8 place-items-center rounded-full text-ink-2 transition-colors hover:bg-well hover:text-ink">
      <motion.span key={theme} initial={{ rotate: -90, opacity: 0 }} animate={{ rotate: 0, opacity: 1 }} transition={{ duration: 0.5, ease: EXPO }}>
        {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      </motion.span>
    </button>
  );
}

export function TopBar() {
  return (
    <header className="topbar relative z-20 border-b border-line bg-glass-2 px-5 py-1.5 backdrop-blur-xl lg:px-8">
      <div className="flex items-center gap-3">
        <Link href="/" className="flex shrink-0 items-center gap-2 text-ink">
          <span className="sm:hidden"><Logo /></span>
          <span className="hidden text-[17px] font-extrabold tracking-[-0.03em] sm:inline">FinSight</span>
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
