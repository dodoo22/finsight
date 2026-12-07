"use client";

// Inline simulated buy (模擬買入) for one company, used from analysis results and the company page.
// Shows the order (latest close, shares, fee, cost) before saving; the trade remembers the analysis run it came from.

import { Check, ShoppingCart } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, cn, ErrorBox, Input, Tabs } from "@/components/ui";
import { post } from "@/lib/api";
import { useAsync, useDebounced } from "@/lib/hooks";

interface Order { code: string; name: string; date: string; price: number; shares: number; fee: number; cost: number }

const nt = (v: number) => Math.round(v).toLocaleString("zh-TW");
const price = (v: number) => v.toLocaleString("zh-TW", { maximumFractionDigits: 2 });

export function QuickBuy({ code, name, runId, onClose }: { code: string; name: string; runId?: number; onClose: () => void }) {
  const [mode, setMode] = useState<"amount" | "shares">("amount");
  const [amount, setAmount] = useState("100000");
  const [shares, setShares] = useState("1000");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<Order | null>(null);

  const order = { code, ...(mode === "amount" ? { amount: Number(amount) || 0 } : { shares: Math.floor(Number(shares) || 0) }) };
  const key = useDebounced(JSON.stringify(order), 350);
  const preview = useAsync<{ order: Order }>(done ? null : key, () => post("/api/paper/trades", { ...JSON.parse(key), preview: true }));
  const o = preview.data?.order ?? (preview.loading ? preview.stale?.order : undefined);

  async function buy() {
    setBusy(true); setErr(null);
    try {
      const r = await post<{ order: Order }>("/api/paper/trades", { ...order, ...(runId ? { run_id: runId } : {}) });
      setDone(r.order);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  if (done) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-[13.5px]">
        <Check className="h-4 w-4 text-good-ink" />
        <span>已模擬買入 {done.name} {done.shares.toLocaleString("zh-TW")} 股（{done.date} 收盤價 {price(done.price)} 元，成本 {nt(done.cost)} 元）。</span>
        <div className="ml-auto flex gap-1.5">
          <Button size="sm" variant="ghost" onClick={onClose}>關閉</Button>
          <Link href="/pnl"><Button size="sm" variant="primary">查看模擬持股</Button></Link>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-[13.5px]">
      <span className="font-medium">模擬買入 {name}</span>
      <Tabs small value={mode} onChange={setMode} items={[{ value: "amount", label: "金額" }, { value: "shares", label: "股數" }]} />
      {mode === "amount" ? (
        <div className="relative">
          <span className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[12px] text-ink-3">NT$</span>
          <Input type="number" min={1} step={1000} className="tabular h-8 w-36 pl-10" value={amount} onChange={(e) => setAmount(e.target.value)} aria-label="投入金額（元）" />
        </div>
      ) : (
        <div className="relative">
          <Input type="number" min={1} step={1000} className="tabular h-8 w-32 pr-8" value={shares} onChange={(e) => setShares(e.target.value)} aria-label="股數" />
          <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[12px] text-ink-3">股</span>
        </div>
      )}
      <span className={cn("text-ink-2 transition-opacity", preview.loading && "opacity-60")}>
        {preview.error ? <span className="text-bad-ink">{preview.error}</span> : !o ? "計算中…" : (
          <>以 <span className="tabular">{o.date}</span> 收盤價 <span className="tabular">{price(o.price)}</span> 元買 <span className="tabular">{o.shares.toLocaleString("zh-TW")}</span> 股，
            含手續費成本 <span className="tabular font-medium text-ink">{nt(o.cost)}</span> 元</>
        )}
      </span>
      <div className="ml-auto flex gap-1.5">
        <Button size="sm" variant="ghost" onClick={onClose}>取消</Button>
        <Button size="sm" variant="primary" loading={busy} disabled={!o || !!preview.error || preview.loading} onClick={buy}>
          <ShoppingCart className="h-3.5 w-3.5" />確認模擬買入
        </Button>
      </div>
      {err && <div className="basis-full"><ErrorBox>{err}</ErrorBox></div>}
    </div>
  );
}
