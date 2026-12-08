"use client";

import { ChevronDown, Moon, Settings, Sun } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { cn, EXPO } from "@/components/ui";
import { useAppearance, useCompare, useMeta } from "@/lib/providers";

type Item = { href: string; label: string; hint?: string };
type Entry = Item | { label: string; items: Item[] };

/** Flat list, used by the narrow (scrolling) nav. */
const NAV: Item[] = [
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

/** Grouped, used by the wide nav: related pages sit in a dropdown; settings is the gear on the right. */
const GROUPS: Entry[] = [
  { href: "/", label: "總覽" },
  { label: "策略", items: [
    { href: "/strategies", label: "我的策略", hint: "建立、編輯與執行分析策略" },
    { href: "/builder", label: "AI 策略建立", hint: "用一句話描述準則" },
    { href: "/history", label: "分析紀錄", hint: "過去每次分析的結果" },
  ] },
  { label: "企業", items: [
    { href: "/explore", label: "企業探索", hint: "搜尋與瀏覽上市櫃公司" },
    { href: "/analysis", label: "財報分析", hint: "單一企業的財報與指標" },
    { href: "/compare", label: "企業比較", hint: "並排比較多家企業" },
    { href: "/watchlist", label: "收藏", hint: "收藏的企業" },
  ] },
  { href: "/lab", label: "策略研究" },
  { href: "/pnl", label: "模擬交易" },
];

const isOn = (href: string, pathname: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));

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
          const on = isOn(href, pathname);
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

function Underline({ id }: { id: string }) {
  return <motion.span layoutId={`nav-line-${id}`} className="absolute bottom-0.5 left-1/2 h-[3px] w-5 -translate-x-1/2 rounded-full bg-accent" transition={{ duration: 0.5, ease: EXPO }} />;
}

const linkCls = (on: boolean) => cn("relative inline-flex items-center gap-1 whitespace-nowrap px-3 py-3 text-[13.5px] tracking-[0.01em] transition-colors",
  on ? "font-medium text-ink" : "text-ink-3 hover:text-ink");

function NavMenu({ label, items }: { label: string; items: Item[] }) {
  const pathname = usePathname();
  const { codes } = useCompare();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const current = items.find((it) => isOn(it.href, pathname));
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div ref={ref} className="relative">
      <button type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}
        className={linkCls(!!current)}>
        {current && <Underline id="wide" />}
        <span className="relative z-[1]">{label}</span>
        <ChevronDown className={cn("relative z-[1] h-3.5 w-3.5 transition-transform", open && "rotate-180")} />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div role="menu" initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.15 }}
            className="absolute left-0 top-full z-30 w-64 pt-1">
            {/* glass over a solid page-colour backing, so the page text never shows through */}
            <div className="rounded-[var(--radius-pane)] bg-page"><div className="pane p-1.5">
              <p className="px-3 pb-1 pt-1.5 text-[11px] tracking-[0.12em] text-ink-3">{label}</p>
              {items.map((it) => {
                const on = isOn(it.href, pathname);
                return (
                  <Link key={it.href} role="menuitem" href={it.href} onClick={() => setOpen(false)} aria-current={on ? "page" : undefined}
                    className={cn("flex items-start gap-2 rounded-[10px] px-3 py-2 transition-colors hover:bg-well", on && "bg-well")}>
                    <span className="min-w-0 flex-1">
                      <span className={cn("flex items-center gap-1.5 text-[13.5px]", on ? "font-medium text-ink" : "text-ink")}>
                        {it.label}
                        {it.href === "/compare" && codes.length > 0 && (
                          <span className="min-w-5 rounded-md bg-pill px-1.5 text-center text-[11.5px] font-medium leading-[18px] text-on-pill">{codes.length}</span>
                        )}
                      </span>
                      {it.hint && <span className="mt-0.5 block text-[12px] text-ink-3">{it.hint}</span>}
                    </span>
                    {on && <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-accent" />}
                  </Link>
                );
              })}
            </div></div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/** Wide nav: top-level links plus dropdowns for related pages. */
function NavGroups() {
  const pathname = usePathname();
  return (
    <nav aria-label="主選單" className="-ml-3 flex items-center gap-1">
      {GROUPS.map((e) => "items" in e ? <NavMenu key={e.label} label={e.label} items={e.items} /> : (
        <Link key={e.href} href={e.href} aria-current={isOn(e.href, pathname) ? "page" : undefined} className={linkCls(isOn(e.href, pathname))}>
          {isOn(e.href, pathname) && <Underline id="wide" />}
          <span className="relative z-[1]">{e.label}</span>
        </Link>
      ))}
    </nav>
  );
}

function SettingsLink() {
  const on = usePathname().startsWith("/settings");
  return (
    <Link href="/settings" aria-label="設定" title="設定" aria-current={on ? "page" : undefined}
      className={cn("grid h-8 w-8 place-items-center rounded-full transition-colors hover:bg-well hover:text-ink", on ? "bg-well text-ink" : "text-ink-2")}>
      <Settings className="h-4 w-4" />
    </Link>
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
      <span title={dataset.ai.enabled ? `已啟用 ${dataset.ai.provider ?? "AI"}（${dataset.ai.model}）` : "未設定 API Key，使用關鍵字規則解析"} className="inline-flex items-center gap-1.5">
        <span className={cn("h-1.5 w-1.5 rounded-full", dataset.ai.enabled ? "bg-accent" : "bg-ink-3")} />
        {dataset.ai.enabled ? `AI：${dataset.ai.provider ?? "已啟用"}` : "AI：示範模式"}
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
        <div className="ml-6 hidden min-w-0 flex-1 lg:flex xl:ml-10"><NavGroups /></div>
        <div className="ml-auto flex shrink-0 items-center gap-2 lg:ml-0">
          <DataChips />
          <span className="hidden lg:inline-flex"><SettingsLink /></span>
          <ThemeToggle />
        </div>
      </div>
      <div className="mt-1 lg:hidden"><NavPills id="narrow" /></div>
    </header>
  );
}
