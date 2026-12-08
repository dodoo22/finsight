"use client";

// UI primitives — Corbel-style glass UI (pill buttons, glass panes, sliding segmented control,
// count-up numbers). All colours come from the theme tokens in globals.css,
// so light / dark and the four palettes apply everywhere. Motion respects prefers-reduced-motion
// (MotionConfig reducedMotion="user" in the root layout).

import clsx from "clsx";
import { AlertTriangle, CheckCircle2, CircleDashed, Info, Loader2, XCircle } from "lucide-react";
import { animate, motion, useMotionValue, useReducedMotion, useTransform } from "motion/react";
import { useEffect, useId, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";

export function cn(...a: Parameters<typeof clsx>) {
  return clsx(...a);
}

/** Motion vocabulary: things arrive fast and settle long, no overshoot. */
export const EXPO: [number, number, number, number] = [0.16, 1, 0.3, 1];
export const SETTLE: [number, number, number, number] = [0.22, 1, 0.36, 1];

type BtnVariant = "primary" | "secondary" | "ghost" | "danger";
export function Button({ variant = "secondary", size = "md", className, loading, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant; size?: "sm" | "md"; loading?: boolean }) {
  return (
    <button
      {...rest}
      disabled={rest.disabled || loading}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg font-medium tracking-[0.01em] transition-colors disabled:cursor-not-allowed disabled:opacity-45",
        size === "sm" ? "h-8 px-3 text-xs" : "h-9 px-4 text-[13.5px]",
        variant === "primary" && "bg-pill text-on-pill hover:bg-[color-mix(in_srgb,var(--color-pill)_84%,var(--color-accent))]",
        variant === "secondary" && "bg-glass-2 text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-glass-3",
        variant === "ghost" && "bg-transparent text-ink-2 hover:bg-well hover:text-ink",
        variant === "danger" && "bg-glass-2 text-bad-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-bad-soft",
        className,
      )}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
      {children}
    </button>
  );
}

/** Glass pane that lands in reading order (pass `i` to stagger). */
export function Card({ className, children, title, actions, subtitle, i = 0, bodyClassName }:
  { className?: string; children: ReactNode; title?: ReactNode; actions?: ReactNode; subtitle?: ReactNode; i?: number; bodyClassName?: string }) {
  return (
    <motion.section
      className={cn("pane", className)}
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.6, ease: EXPO, delay: 0.03 + i * 0.04 }}
    >
      {(title || actions) && (
        <header className="flex items-start justify-between gap-3 px-5 pt-4">
          <div className="min-w-0">
            <h3 className="text-[13px] font-semibold tracking-[0.06em] text-ink">{title}</h3>
            {subtitle && <p className="mt-0.5 text-xs text-ink-3">{subtitle}</p>}
          </div>
          {actions && <div className="flex items-center gap-1.5">{actions}</div>}
        </header>
      )}
      <div className={cn("px-5 pb-5", title || actions ? "pt-3" : "pt-5", bodyClassName)}>{children}</div>
    </motion.section>
  );
}

export function Badge({ children, tone = "neutral", className }:
  { children: ReactNode; tone?: "neutral" | "accent" | "good" | "bad" | "warn" | "outline"; className?: string }) {
  return (
    <span className={cn(
      "inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11.5px] font-medium leading-[17px]",
      tone === "neutral" && "bg-well text-ink-2",
      tone === "outline" && "text-ink-2 shadow-[inset_0_0_0_1px_var(--color-line-strong)]",
      tone === "accent" && "bg-accent-soft text-accent-ink",
      tone === "good" && "bg-good-soft text-good-ink",
      tone === "bad" && "bg-bad-soft text-bad-ink",
      tone === "warn" && "bg-warn-soft text-warn-ink",
      className,
    )}>{children}</span>
  );
}

/** Status is never colour-alone: icon + label + colour. */
export function StatusBadge({ status, compact }: { status: string; compact?: boolean }) {
  const map: Record<string, { icon: ReactNode; label: string; tone: "good" | "bad" | "warn" | "neutral" }> = {
    pass: { icon: <CheckCircle2 className="h-3 w-3" />, label: "符合", tone: "good" },
    fail: { icon: <XCircle className="h-3 w-3" />, label: "未符合", tone: "bad" },
    missing: { icon: <CircleDashed className="h-3 w-3" />, label: "資料不足", tone: "warn" },
    full: { icon: <CheckCircle2 className="h-3 w-3" />, label: "完全符合", tone: "good" },
    partial: { icon: <Info className="h-3 w-3" />, label: "部分符合", tone: "neutral" },
    insufficient: { icon: <CircleDashed className="h-3 w-3" />, label: "資料不足", tone: "warn" },
  };
  const m = map[status] ?? { icon: null, label: status, tone: "neutral" as const };
  return <Badge tone={m.tone} className={compact ? "px-1.5" : undefined}>{m.icon}{!compact && m.label}</Badge>;
}

export function RiskBadge({ level, children }: { level: string; children: ReactNode }) {
  return (
    <Badge tone={level === "high" ? "bad" : level === "medium" ? "warn" : "neutral"}>
      <AlertTriangle className="h-3 w-3" />{children}
    </Badge>
  );
}

const FIELD = "rounded-lg bg-glass-2 text-[14px] text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] outline-none transition-shadow placeholder:text-ink-3 focus:shadow-[inset_0_0_0_1.5px_var(--color-accent)] disabled:opacity-60";

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cn("h-9 px-3", FIELD, props.className)} />;
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select {...rest} className={cn("h-9 cursor-pointer px-2.5", FIELD, className)}>
      {children}
    </select>
  );
}

export function Field({ label, children, hint, className }: { label: string; children: ReactNode; hint?: string; className?: string }) {
  return (
    <label className={cn("flex flex-col gap-1", className)}>
      <span className="text-[12px] font-medium tracking-[0.02em] text-ink-3">{label}</span>
      {children}
      {hint && <span className="text-[12px] text-ink-3">{hint}</span>}
    </label>
  );
}

/** Segmented control: a pill that slides on x to the selected item. */
export function Tabs<T extends string>({ value, onChange, items, small }:
  { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode }[]; small?: boolean }) {
  const id = useId();
  return (
    <div className="relative inline-flex rounded-lg bg-well p-[3px]" role="group">
      {items.map((it) => {
        const on = value === it.value;
        return (
          <button key={it.value} type="button" aria-pressed={on} onClick={() => onChange(it.value)}
            className={cn("relative whitespace-nowrap rounded-md font-medium transition-colors",
              small ? "h-7 px-3 text-xs" : "h-8 px-3.5 text-[13.5px]", on ? "text-ink" : "text-ink-3 hover:text-ink")}>
            {on && (
              <motion.span layoutId={`seg-${id}`} className="absolute inset-0 rounded-md bg-glass-3 shadow-[0_1px_2px_rgb(17_17_17/0.1),inset_0_0_0_1px_var(--color-line)]"
                transition={{ duration: 0.5, ease: EXPO }} />
            )}
            <span className="relative z-[1] inline-flex items-center gap-1">{it.label}</span>
          </button>
        );
      })}
    </div>
  );
}

/** Page title: settles in as one line. */
export function RiseTitle({ text }: { text: string }) {
  return (
    <motion.h1 className="whitespace-nowrap text-[28px] font-light leading-[1.15] tracking-[-0.015em] lg:text-[32px]"
      initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, ease: EXPO }}>
      {text}
    </motion.h1>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-3 border-b border-line pb-5">
      <div className="min-w-0">
        <span aria-hidden="true" className="mb-3.5 block h-[2px] w-9 rounded-full bg-accent" />
        {/* title | hairline | quiet description, like a section header */}
        <div className="flex flex-wrap items-center gap-x-6 gap-y-1.5">
          <RiseTitle text={title} />
          {description && (
            <motion.div className="flex min-w-0 items-center gap-6 text-[12.5px] leading-relaxed tracking-[0.04em] text-ink-3"
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.6, delay: 0.25 }}>
              <span aria-hidden="true" className="hidden h-9 w-px shrink-0 bg-line-strong lg:block" />
              <div className="max-w-[720px]">{description}</div>
            </motion.div>
          )}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** A number that counts to its value through a formatter. */
export function Count({ value, format = (n) => Math.round(n).toLocaleString("zh-TW"), duration = 1.1, delay = 0.2 }:
  { value: number; format?: (n: number) => string; duration?: number; delay?: number }) {
  const reduce = useReducedMotion();
  const mv = useMotionValue(0);
  const text = useTransform(mv, (v) => format(v));
  useEffect(() => {
    if (reduce) { mv.set(value); return; }
    const c = animate(mv, value, { duration, delay, ease: [0.33, 1, 0.68, 1] });
    return () => c.stop();
  }, [value, duration, delay, reduce, mv]);
  return <motion.span className="tabular">{text}</motion.span>;
}

export type TileTone = "sky" | "mint" | "lemon" | "coral";

/** KPI tile. `tone` gives a solid Corbel tile; numbers count up. */
export function Stat({ label, value, sub, tone, i = 0, icon }:
  { label: ReactNode; value: ReactNode; sub?: ReactNode; tone?: TileTone; i?: number; icon?: ReactNode }) {
  return (
    <motion.div
      className={cn(tone ? cn("tile", `tile-${tone}`) : "pane", "px-5 py-4")}
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.6, ease: SETTLE, delay: 0.1 + i * 0.05 }}
    >
      <div className={cn("flex items-center gap-1.5 text-[12px] tracking-[0.04em]", tone ? "tile-sub" : "text-ink-3")}>{icon}{label}</div>
      <div className="mt-3 text-[28px] font-normal leading-none tracking-[-0.02em]">
        {typeof value === "number" ? <Count value={value} /> : value}
      </div>
      {sub && <div className={cn("mt-2 text-xs", tone ? "tile-sub" : "text-ink-3")}>{sub}</div>}
    </motion.div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-line-strong px-4 py-10 text-center text-[14px] text-ink-3">{children}</div>;
}

export function Loading({ label = "載入中…" }: { label?: string }) {
  return <div className="flex items-center gap-2 px-1 py-6 text-[14px] text-ink-3"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>;
}

export function ErrorBox({ children }: { children: ReactNode }) {
  return <div className="rounded-lg bg-bad-soft px-3.5 py-2.5 text-[14px] text-bad-ink">{children}</div>;
}

export function SimNotice({ className }: { className?: string }) {
  return (
    <Badge tone="warn" className={className}>
      <AlertTriangle className="h-3 w-3" />模擬資料
    </Badge>
  );
}

export function Th({ children, className, onClick, sorted }:
  { children?: ReactNode; className?: string; onClick?: () => void; sorted?: "asc" | "desc" | null }) {
  return (
    <th onClick={onClick}
      className={cn("sticky top-0 z-10 whitespace-nowrap border-b border-line bg-surface/90 px-3 py-2.5 text-left text-[12px] font-normal tracking-[0.03em] text-ink-3 backdrop-blur",
        onClick && "cursor-pointer select-none hover:text-ink", className)}>
      {children}{sorted === "asc" ? " ↑" : sorted === "desc" ? " ↓" : ""}
    </th>
  );
}

export function Td({ children, className, ...rest }: { children?: ReactNode; className?: string; colSpan?: number }) {
  return <td {...rest} className={cn("border-b border-line px-3 py-3 align-middle", className)}>{children}</td>;
}
