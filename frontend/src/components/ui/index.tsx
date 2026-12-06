"use client";

// Small UI primitives in the spirit of shadcn/ui (copy-in components, Tailwind only).
// Deliberately restrained: hairline borders, small radii, no gradients or decorative motion.

import clsx from "clsx";
import { AlertTriangle, CheckCircle2, CircleDashed, Info, Loader2, XCircle } from "lucide-react";
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes } from "react";

export function cn(...a: Parameters<typeof clsx>) {
  return clsx(...a);
}

type BtnVariant = "primary" | "secondary" | "ghost" | "danger";
export function Button({ variant = "secondary", size = "md", className, loading, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: BtnVariant; size?: "sm" | "md"; loading?: boolean }) {
  return (
    <button
      {...rest}
      disabled={rest.disabled || loading}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-md border font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 whitespace-nowrap",
        size === "sm" ? "h-7 px-2.5 text-xs" : "h-8 px-3 text-[13px]",
        variant === "primary" && "border-accent bg-accent text-white hover:bg-[#17579f]",
        variant === "secondary" && "border-line-strong bg-surface text-ink hover:bg-page",
        variant === "ghost" && "border-transparent bg-transparent text-ink-2 hover:bg-page hover:text-ink",
        variant === "danger" && "border-line-strong bg-surface text-bad-ink hover:bg-red-50",
        className,
      )}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
      {children}
    </button>
  );
}

export function Card({ className, children, title, actions, subtitle }:
  { className?: string; children: ReactNode; title?: ReactNode; actions?: ReactNode; subtitle?: ReactNode }) {
  return (
    <section className={cn("rounded-lg border border-line bg-surface", className)}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-3 border-b border-line px-4 py-2.5">
          <div>
            <h3 className="text-[13px] font-semibold text-ink">{title}</h3>
            {subtitle && <p className="mt-0.5 text-xs text-ink-3">{subtitle}</p>}
          </div>
          {actions && <div className="flex items-center gap-1.5">{actions}</div>}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Badge({ children, tone = "neutral", className }:
  { children: ReactNode; tone?: "neutral" | "accent" | "good" | "bad" | "warn" | "outline"; className?: string }) {
  return (
    <span className={cn(
      "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium leading-4 whitespace-nowrap",
      tone === "neutral" && "bg-page text-ink-2 border border-line",
      tone === "outline" && "border border-line-strong text-ink-2",
      tone === "accent" && "bg-accent-soft text-accent",
      tone === "good" && "bg-green-50 text-good-ink",
      tone === "bad" && "bg-red-50 text-bad-ink",
      tone === "warn" && "bg-amber-50 text-warn-ink",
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
  return <Badge tone={m.tone}>{m.icon}{!compact && m.label}</Badge>;
}

export function RiskBadge({ level, children }: { level: string; children: ReactNode }) {
  return (
    <Badge tone={level === "high" ? "bad" : level === "medium" ? "warn" : "neutral"}>
      <AlertTriangle className="h-3 w-3" />{children}
    </Badge>
  );
}

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cn("h-8 rounded-md border border-line-strong bg-surface px-2 text-[13px] outline-none focus:border-accent focus:ring-2 focus:ring-accent/15", props.className)} />;
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select {...rest} className={cn("h-8 rounded-md border border-line-strong bg-surface px-1.5 text-[13px] outline-none focus:border-accent", className)}>
      {children}
    </select>
  );
}

export function Field({ label, children, hint, className }: { label: string; children: ReactNode; hint?: string; className?: string }) {
  return (
    <label className={cn("flex flex-col gap-1", className)}>
      <span className="text-[11px] font-medium text-ink-3">{label}</span>
      {children}
      {hint && <span className="text-[11px] text-ink-3">{hint}</span>}
    </label>
  );
}

export function Tabs<T extends string>({ value, onChange, items }:
  { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode }[] }) {
  return (
    <div className="inline-flex rounded-md border border-line bg-page p-0.5">
      {items.map((it) => (
        <button key={it.value} onClick={() => onChange(it.value)}
          className={cn("rounded px-2.5 py-1 text-xs font-medium", value === it.value ? "bg-surface text-ink shadow-sm" : "text-ink-3 hover:text-ink")}>
          {it.label}
        </button>
      ))}
    </div>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-[13px] text-ink-2">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="rounded-lg border border-line bg-surface px-4 py-3">
      <div className="text-xs text-ink-3">{label}</div>
      <div className="mt-1 text-2xl font-semibold tracking-tight">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-ink-3">{sub}</div>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-md border border-dashed border-line-strong px-4 py-8 text-center text-[13px] text-ink-3">{children}</div>;
}

export function Loading({ label = "載入中…" }: { label?: string }) {
  return <div className="flex items-center gap-2 px-1 py-6 text-[13px] text-ink-3"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>;
}

export function ErrorBox({ children }: { children: ReactNode }) {
  return <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-bad-ink">{children}</div>;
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
      className={cn("sticky top-0 z-10 border-b border-line bg-page px-3 py-2 text-left text-[11px] font-medium text-ink-3 whitespace-nowrap",
        onClick && "cursor-pointer select-none hover:text-ink", className)}>
      {children}{sorted === "asc" ? " ↑" : sorted === "desc" ? " ↓" : ""}
    </th>
  );
}

export function Td({ children, className, ...rest }: { children?: ReactNode; className?: string; colSpan?: number }) {
  return <td {...rest} className={cn("border-b border-line px-3 py-2 align-middle", className)}>{children}</td>;
}
