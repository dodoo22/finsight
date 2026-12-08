"use client";

import { ArrowDownRight, ArrowUpRight, RotateCcw, Search, ShoppingCart, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, useMemo, useState, type ReactNode } from "react";
import { PriceChart } from "@/components/charts";
import { Badge, Button, Card, cn, Empty, ErrorBox, Field, Input, Loading, PageHeader, Stat, Tabs, Td, Th } from "@/components/ui";
import { del, post } from "@/lib/api";
import { useApi, useAsync, useDebounced } from "@/lib/hooks";

interface Co { code: string; name: string; industry: string }
interface DivEvent { type: "cash" | "stock"; date: string; per_share: number; period: string; pay_date?: string | null; shares: number; amount?: number; shares_added?: number }
interface Fill { date: string; price: number; shares: number; value: number; fee: number; cost: number }
interface Order extends Fill { code: string; name: string }
interface Trade {
  id: number; code: string; name: string; status: "open" | "closed"; shares: number; note: string;
  include_fees: boolean; include_dividends: boolean; error: string | null;
  buy?: Fill; sell?: { date: string; price: number; shares: number; value: number; fee: number; tax: number; proceeds: number };
  dividends_cash?: number; pnl?: number; return_pct?: number; holding_days?: number; last_price_date?: string;
  if_sold?: IfSold | null;
  source: { run_id: number | null; strategy_name: string; classification: string | null; score: number | null } | null;
}
/** Open position: the net result if it were sold now (after selling fee and tax). */
interface IfSold { pnl: number; return_pct: number; fee: number; tax: number }
interface Totals {
  count: number; open_count: number; closed_count: number; cost: number; open_cost: number; open_value: number;
  unrealized_pnl: number; realized_pnl: number; pnl: number; return_pct: number | null; as_of: string | null;
}
interface Portfolio { trades: Trade[]; totals: Totals; data_source: string }
interface Pnl {
  trade: { id: number; status: "open" | "closed"; note: string };
  if_sold: IfSold | null;
  company: { code: string; name: string };
  data_source: string;
  buy: { date: string; price: number; shares: number; value: number; fee: number; cost: number };
  sell: { date: string; price: number; shares: number; value: number; fee: number; tax: number; proceeds: number };
  dividends: { cash: number; events: DivEvent[] };
  pnl: number; price_pnl: number; return_pct: number; annualized_pct: number | null; holding_days: number;
  max_drawdown_pct: number; max_drawdown_date: string | null;
  high: { date: string; price: number }; low: { date: string; price: number };
  price_range: { first: string; last: string };
  series: { date: string; close: number }[];
  notes: string[]; assumptions: string[];
}

const nt = (v: number) => `${v < 0 ? "−" : ""}${Math.abs(Math.round(v)).toLocaleString("zh-TW")}`;
const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(Math.round(v)).toLocaleString("zh-TW")}`;
const pct = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)}%`;
const price = (v: number) => v.toLocaleString("zh-TW", { maximumFractionDigits: 2 });

const tone = (v: number) => (v > 0 ? "text-good-ink" : v < 0 ? "text-bad-ink" : "text-ink");

function holding(days: number) {
  const y = Math.floor(days / 365);
  const m = Math.floor((days % 365) / 30.44);
  return y ? `${y} 年${m ? ` ${m} 個月` : ""}` : m ? `${m} 個月` : `${days} 天`;
}

/** Searchable company picker: type a code or name, pick from the matches. */
function CompanyPicker({ companies, value, onChange }: { companies: Co[]; value: string; onChange: (code: string) => void }) {
  const current = companies.find((c) => c.code === value);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const matches = useMemo(() => {
    const s = q.trim();
    if (!s) return companies.slice(0, 8);
    return companies.filter((c) => c.code.startsWith(s) || c.name.includes(s)).slice(0, 8);
  }, [companies, q]);
  return (
    <div className="relative">
      <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-3" />
      <Input className="w-full pl-8" value={open ? q : current ? `${current.code} ${current.name}` : q}
        placeholder="輸入代號或名稱" aria-label="公司"
        onFocus={() => { setQ(""); setOpen(true); }} onBlur={() => setTimeout(() => setOpen(false), 120)}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && matches[0]) { onChange(matches[0].code); setOpen(false); (e.target as HTMLInputElement).blur(); } }} />
      {open && (
        <ul className="pop absolute inset-x-0 top-full z-30 mt-1 max-h-72 overflow-auto rounded-xl py-1 text-[14px]" role="listbox">
          {matches.length === 0 ? <li className="px-3 py-2 text-ink-3">找不到符合的公司</li> : matches.map((c) => (
            <li key={c.code}>
              <button type="button" role="option" aria-selected={c.code === value}
                onMouseDown={(e) => e.preventDefault()} onClick={() => { onChange(c.code); setOpen(false); }}
                className={cn("flex w-full items-center gap-2 px-3 py-1.5 text-left hover:bg-well", c.code === value && "bg-well")}>
                <span className="tabular text-ink-3">{c.code}</span><span className="font-medium">{c.name}</span>
                <span className="ml-auto truncate text-[12px] text-ink-3">{c.industry}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Row({ label, value, sub, strong }: { label: string; value: string; sub?: string; strong?: boolean }) {
  return (
    <div className={cn("flex items-baseline justify-between gap-3 py-2", strong ? "border-t border-line-strong pt-3 font-semibold" : "border-t border-line")}>
      <span className={strong ? "text-ink" : "text-ink-2"}>{label}{sub && <span className="ml-1.5 text-[12px] text-ink-3">{sub}</span>}</span>
      <span className="tabular">{value}</span>
    </div>
  );
}


/** Up/down marker so gain and loss never rely on colour alone. */
function Signed({ v, children }: { v: number; children: ReactNode }) {
  return (
    <span className={cn("tabular inline-flex items-center gap-0.5", tone(v))}>
      {v > 0 ? <ArrowUpRight className="h-3.5 w-3.5" /> : v < 0 ? <ArrowDownRight className="h-3.5 w-3.5" /> : null}{children}
    </span>
  );
}

function SimRequired({ error }: { error: string }) {
  return (
    <ErrorBox>
      {error}
      {error.includes("模擬資料") && <> <Link href="/settings" className="font-semibold underline">前往設定</Link></>}
    </ErrorBox>
  );
}

// ------------------------------------------------------------------ buy
function BuyPanel({ onBought }: { onBought: (id: number) => void }) {
  const params = useSearchParams();
  const router = useRouter();
  const companies = useApi<{ companies: Co[] }>("/api/companies");
  const list = useMemo(() => [...(companies.data?.companies ?? [])].sort((a, b) => a.code.localeCompare(b.code)), [companies.data]);
  const code = params.get("code") ?? (list.find((c) => c.code === "2330") ?? list[0])?.code ?? "";
  const setCode = (c: string) => router.replace(`/pnl?code=${c}`, { scroll: false });

  const [mode, setMode] = useState<"amount" | "shares">("amount");
  const [amount, setAmount] = useState("100000");
  const [shares, setShares] = useState("1000");
  const [fees, setFees] = useState(true);
  const [divs, setDivs] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const order = code ? {
    code, include_fees: fees, include_dividends: divs,
    ...(mode === "amount" ? { amount: Number(amount) || 0 } : { shares: Math.floor(Number(shares) || 0) }),
  } : null;
  const key = useDebounced(order ? JSON.stringify(order) : null, 350);
  const preview = useAsync<{ order: Order }>(key, () => post("/api/paper/trades", { ...JSON.parse(key as string), preview: true }));
  const o = preview.data?.order ?? (preview.loading ? preview.stale?.order : undefined);

  async function submit() {
    if (!order) return;
    setBusy(true); setErr(null);
    try {
      const r = await post<{ trade: Trade }>("/api/paper/trades", order);
      onBought(r.trade.id);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <Card title="模擬買入" subtitle="以最新收盤價買進，之後回來看賺了多少" className="self-start lg:sticky lg:top-2" bodyClassName="space-y-4">
      <Field label="公司">
        {companies.data ? <CompanyPicker companies={list} value={code} onChange={setCode} /> : <Input disabled placeholder="載入中…" />}
      </Field>
      <div className="space-y-2">
        <span className="text-[12px] font-medium tracking-[0.02em] text-ink-3">買進數量</span>
        <div><Tabs small value={mode} onChange={setMode} items={[{ value: "amount", label: "金額" }, { value: "shares", label: "股數" }]} /></div>
        {mode === "amount" ? (
          <div className="relative">
            <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[13px] text-ink-3">NT$</span>
            <Input type="number" min={1} step={1000} className="tabular w-full pl-11" value={amount} onChange={(e) => setAmount(e.target.value)} aria-label="投入金額（元）" />
          </div>
        ) : (
          <div className="relative">
            <Input type="number" min={1} step={1000} className="tabular w-full pr-10" value={shares} onChange={(e) => setShares(e.target.value)} aria-label="股數" />
            <span className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[13px] text-ink-3">股</span>
          </div>
        )}
        <p className="text-[12px] text-ink-3">{mode === "amount" ? "依成交價換算成整股（可含零股），含手續費不超過此金額。" : "1 張 = 1,000 股，也可輸入零股。"}</p>
      </div>
      <div className="space-y-2 border-t border-line pt-3 text-[14px]">
        <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={fees} onChange={(e) => setFees(e.target.checked)} />計入手續費與證交稅</label>
        <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={divs} onChange={(e) => setDivs(e.target.checked)} />計入持有期間的股利</label>
      </div>

      <div className="rounded-lg bg-well px-3.5 py-3 text-[13.5px]">
        <div className="mb-1.5 text-[12px] font-medium tracking-[0.02em] text-ink-3">委託預覽</div>
        {preview.error ? <p className="text-bad-ink">{preview.error}</p> : !o ? <p className="text-ink-3">計算中…</p> : (
          <div className={cn("space-y-1 transition-opacity", preview.loading && "opacity-60")}>
            <div className="flex justify-between"><span className="text-ink-2">成交價</span><span className="tabular">{price(o.price)} 元</span></div>
            <div className="flex justify-between"><span className="text-ink-2">股數</span><span className="tabular">{o.shares.toLocaleString("zh-TW")} 股</span></div>
            {fees && <div className="flex justify-between"><span className="text-ink-2">手續費</span><span className="tabular">{nt(o.fee)} 元</span></div>}
            <div className="flex justify-between border-t border-line pt-1 font-medium"><span>買進成本</span><span className="tabular">{nt(o.cost)} 元</span></div>
            <p className="pt-1 text-[12px] text-ink-3">以 {o.date} 收盤價成交。台股沒有盤中即時價，收盤後資料更新，之後的漲跌會反映在持股損益。</p>
          </div>
        )}
      </div>
      {err && <ErrorBox>{err}</ErrorBox>}
      <Button variant="primary" className="h-10 w-full" loading={busy} disabled={!o || !!preview.error || preview.loading} onClick={submit}>
        <ShoppingCart className="h-4 w-4" />模擬買入{o ? ` ${o.name}` : ""}
      </Button>
    </Card>
  );
}

// ------------------------------------------------------------------ holdings
function SellForm({ trade, onDone, onCancel }: { trade: Trade; onDone: () => void; onCancel: () => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function confirmSell() {
    setBusy(true); setErr(null);
    try { await post(`/api/paper/trades/${trade.id}/sell`, {}); onDone(); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  }
  return (
    <div className="flex flex-wrap items-center gap-2 py-1 text-[13.5px]">
      <span className="text-ink-2">
        以最新收盤價{trade.sell ? `（${trade.sell.date}・${price(trade.sell.price)} 元）` : ""}賣出 {trade.name} 全部 {trade.sell?.shares.toLocaleString("zh-TW") ?? trade.shares} 股
        {trade.if_sold && <>；扣賣出手續費 {nt(trade.if_sold.fee)} 元與證交稅 {nt(trade.if_sold.tax)} 元後，損益 <Signed v={trade.if_sold.pnl}>{signed(trade.if_sold.pnl)}</Signed> 元</>}
      </span>
      <div className="ml-auto flex gap-1.5">
        <Button size="sm" variant="ghost" onClick={onCancel}>取消</Button>
        <Button size="sm" variant="primary" loading={busy} onClick={confirmSell}>確認模擬賣出</Button>
      </div>
      {err && <div className="basis-full"><ErrorBox>{err}</ErrorBox></div>}
    </div>
  );
}

function TradeTable({ trades, closed, selected, onSelect, reload }:
  { trades: Trade[]; closed?: boolean; selected: number | null; onSelect: (id: number) => void; reload: () => void }) {
  const [selling, setSelling] = useState<number | null>(null);
  const cols = closed ? 9 : 8;
  return (
    <div className="-mx-5 overflow-x-auto">
      <table className="w-full whitespace-nowrap text-[14px]">
        <thead>
          <tr>
            <Th className="pl-5">公司</Th><Th>買進</Th><Th className="text-right">股數</Th><Th className="text-right">成本</Th>
            {closed ? <Th>賣出</Th> : null}
            <Th className="text-right">{closed ? "賣出價" : "最新收盤"}</Th>
            <Th className="text-right">{closed ? "已實現損益" : "未實現損益"}</Th><Th className="text-right">報酬率</Th>
            <Th className="pr-5 text-right"><span className="sr-only">操作</span></Th>
          </tr>
        </thead>
        <tbody>
          {trades.map((t) => (
            <Fragment key={t.id}>
              <tr className={cn("row-hover cursor-pointer", selected === t.id && "row-selected")} onClick={() => onSelect(t.id)}>
                <Td className="pl-5">
                  <span className="tabular text-ink-3">{t.code}</span> <span className="font-medium">{t.name}</span>
                  {t.source && <SourceLine source={t.source} />}
                </Td>
                {t.error || !t.buy || !t.sell ? (
                  <Td colSpan={cols - 2} className="text-[13px] text-warn-ink">無法計算：{t.error}</Td>
                ) : (<>
                  <Td className="tabular text-ink-2">{t.buy.date}<span className="ml-1.5 text-ink-3">@{price(t.buy.price)}</span></Td>
                  <Td className="tabular text-right">{t.sell.shares.toLocaleString("zh-TW")}</Td>
                  <Td className="tabular text-right">{nt(t.buy.cost)}</Td>
                  {closed ? <Td className="tabular text-ink-2">{t.sell.date}</Td> : null}
                  <Td className="tabular text-right">{price(t.sell.price)}<span className="ml-1.5 text-[12px] text-ink-3">{t.sell.date.slice(5)}</span></Td>
                  <Td className="text-right"><Signed v={t.pnl!}>{signed(t.pnl!)}</Signed></Td>
                  <Td className="text-right"><Signed v={t.return_pct!}>{pct(t.return_pct!)}</Signed></Td>
                </>)}
                <Td className="pr-5 text-right">
                  <div className="inline-flex gap-1" onClick={(e) => e.stopPropagation()}>
                    {closed ? (
                      <Button size="sm" variant="ghost" title="取消賣出，改回持有中" onClick={async () => { await post(`/api/paper/trades/${t.id}/reopen`, {}); reload(); }}>
                        <RotateCcw className="h-3.5 w-3.5" />取消賣出
                      </Button>
                    ) : !t.error && (
                      <Button size="sm" onClick={() => setSelling(selling === t.id ? null : t.id)}>模擬賣出</Button>
                    )}
                    <Button size="sm" variant="ghost" aria-label={`刪除 ${t.name} 這筆模擬交易`}
                      onClick={async () => { if (confirm(`刪除 ${t.code} ${t.name} 這筆模擬交易？`)) { await del(`/api/paper/trades/${t.id}`); reload(); } }}>
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </Td>
              </tr>
              {selling === t.id && (
                <tr><td colSpan={cols} className="border-b border-line bg-well px-5 py-2">
                  <SellForm trade={t} onCancel={() => setSelling(null)} onDone={() => { setSelling(null); reload(); }} />
                </td></tr>
              )}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const CLASS_TEXT: Record<string, string> = { full: "完全符合", partial: "部分符合", insufficient: "資料不足", fail: "不符合" };

/** Where the idea came from: the analysis run, with the verdict and score at the time of purchase. */
function SourceLine({ source }: { source: NonNullable<Trade["source"]> }) {
  const text = [`來自「${source.strategy_name}」`, source.classification && CLASS_TEXT[source.classification],
    source.score !== null && `${source.score.toFixed(1)} 分`].filter(Boolean).join("・");
  return (
    <div className="text-[12px] text-ink-3">
      {source.run_id ? <Link href={`/analysis?run=${source.run_id}`} onClick={(e) => e.stopPropagation()} className="hover:text-ink hover:underline">{text}</Link> : text}
    </div>
  );
}

// ------------------------------------------------------------------ detail
function TradeDetail({ id, version }: { id: number; version: number }) {
  const { data: r, error, loading } = useApi<Pnl>(`/api/paper/trades/${id}?v=${version}`);
  if (error) return <ErrorBox>{error}</ErrorBox>;
  if (!r) return <Loading />;
  const open = r.trade.status === "open";
  const fees = r.buy.fee > 0 || r.sell.fee > 0;
  return (
    <div className={cn("space-y-4 transition-opacity", loading && "opacity-60")}>
      <div className="flex flex-wrap items-center gap-2 pt-2 text-[14px]">
        <Link href={`/companies/${r.company.code}`} className="text-[16px] font-semibold hover:text-accent">
          <span className="tabular text-ink-3">{r.company.code}</span> {r.company.name}
        </Link>
        <Badge tone={open ? "neutral" : "outline"}>{open ? "持有中" : "已賣出"}</Badge>
        <span className="text-ink-3">{r.buy.date} 買進 → {open ? `持有中（股價至 ${r.sell.date}）` : `${r.sell.date} 賣出`}</span>
        <span className="text-ink-3">・持有 {holding(r.holding_days)}{r.annualized_pct !== null && `・年化 ${pct(r.annualized_pct)}`}</span>
      </div>

      <Card title="股價走勢" subtitle="陰影為持有期間；收盤價（元），未還原權息">
        <PriceChart data={r.series} buy={r.buy} sell={r.sell} />
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="損益明細" subtitle="金額單位：元" bodyClassName="text-[14px]">
          <Row label="買進" sub={`${r.buy.date}・${price(r.buy.price)} 元 × ${r.buy.shares.toLocaleString("zh-TW")} 股`} value={nt(r.buy.value)} />
          {fees && <Row label="買進手續費" value={nt(r.buy.fee)} />}
          <Row label="投入成本" value={nt(r.buy.cost)} strong />
          {open ? (<>
            <Row label="目前市值" sub={`${r.sell.date} 收盤・${price(r.sell.price)} 元 × ${r.sell.shares.toLocaleString("zh-TW")} 股`} value={nt(r.sell.value)} />
            <Row label="已領現金股利" sub={`${r.dividends.events.filter((e) => e.type === "cash").length} 次`} value={signed(r.dividends.cash)} />
            <Row label="未實現損益" value={`${signed(r.pnl)}（${pct(r.return_pct)}）`} strong />
            {r.if_sold && fees && (
              <p className="mt-2 text-[12.5px] text-ink-3">
                還沒賣出，所以未扣賣出成本。若現在賣出：手續費 −{nt(r.if_sold.fee)}、證交稅 −{nt(r.if_sold.tax)}，淨損益 {signed(r.if_sold.pnl)}（{pct(r.if_sold.return_pct)}）。
              </p>
            )}
          </>) : (<>
            <Row label="賣出" sub={`${r.sell.date}・${price(r.sell.price)} 元 × ${r.sell.shares.toLocaleString("zh-TW")} 股`} value={nt(r.sell.value)} />
            {fees && <Row label="賣出手續費" value={signed(-r.sell.fee)} />}
            {fees && <Row label="證券交易稅" value={signed(-r.sell.tax)} />}
            <Row label="賣出淨額" value={nt(r.sell.proceeds)} strong />
            <Row label="價差損益" value={signed(r.price_pnl)} />
            <Row label="現金股利" sub={`${r.dividends.events.filter((e) => e.type === "cash").length} 次`} value={signed(r.dividends.cash)} />
            <Row label="已實現損益" value={`${signed(r.pnl)}（${pct(r.return_pct)}）`} strong />
          </>)}
        </Card>

        <Card title="持有期間表現" bodyClassName="text-[14px]">
          <Row label="期間最高收盤" sub={r.high.date} value={`${price(r.high.price)} 元`} />
          <Row label="期間最低收盤" sub={r.low.date} value={`${price(r.low.price)} 元`} />
          <Row label="最大跌幅" sub={r.max_drawdown_date ? `低點 ${r.max_drawdown_date}` : "持有期間未曾回落"} value={`${r.max_drawdown_pct.toFixed(2)}%`} />
          <div className="mt-3">
            <div className="mb-1.5 text-[12px] font-medium text-ink-3">持有期間的除權息（{r.dividends.events.length} 次）</div>
            {r.dividends.events.length === 0 ? <p className="text-[13px] text-ink-3">持有期間沒有除權息，或這筆未計入股利。</p> : (
              <ul className="thin-scroll max-h-56 space-y-1 overflow-auto pr-1 text-[13px]">
                {r.dividends.events.map((e, k) => (
                  <li key={k} className="flex items-baseline gap-2">
                    <span className="tabular w-[84px] shrink-0 text-ink-3">{e.date}</span>
                    <span className="text-ink-2">{e.type === "cash" ? `現金 ${price(e.per_share)} 元／股` : `股票 ${price(e.per_share)} 元／股`}</span>
                    <span className="tabular ml-auto">{e.type === "cash" ? `+${(e.amount ?? 0).toLocaleString("zh-TW")} 元` : `+${(e.shares_added ?? 0).toLocaleString("zh-TW")} 股`}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Card>
      </div>
      <div className="space-y-1 px-1 text-[12.5px] leading-relaxed text-ink-3">
        {r.notes.map((n) => <p key={n} className="text-warn-ink">・{n}</p>)}
        {r.assumptions.map((n) => <p key={n}>・{n}</p>)}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ page
export function PnlView() {
  const [version, setVersion] = useState(0);
  const { data, error, loading } = useApi<Portfolio>(`/api/paper/trades?v=${version}`);
  const [picked, setPicked] = useState<number | null>(null);
  const reload = () => setVersion((v) => v + 1);

  const trades = data?.trades ?? [];
  const openT = trades.filter((t) => t.status === "open");
  const closedT = trades.filter((t) => t.status === "closed");
  const selected = picked !== null && trades.some((t) => t.id === picked) ? picked : trades[0]?.id ?? null;
  const tt = data?.totals;

  return (
    <div className="mx-auto max-w-[1500px] p-6">
      <PageHeader title="模擬交易"
        description={<>現在模擬買進，之後回來看這些紙上持股賺了多少；隨時可以模擬賣出。用 FinMind 真實收盤價，不會真的下單。{tt?.as_of && <span className="ml-1 text-ink-2">股價更新至 {tt.as_of}。</span>}</>} />

      <div className="grid gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
        <BuyPanel onBought={(id) => { setPicked(id); reload(); }} />

        <div className="min-w-0 space-y-4">
          {error ? <SimRequired error={error} /> : !data ? (loading ? <Loading /> : null) : trades.length === 0 ? (
            <Card><Empty>還沒有模擬持股。在左邊選公司和金額，按「模擬買入」，之後回來就能看到損益。</Empty></Card>
          ) : (<>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <Stat tone="sky" i={0} label="總損益" icon={tt!.pnl >= 0 ? <ArrowUpRight className="h-4 w-4" /> : <ArrowDownRight className="h-4 w-4" />}
                value={<span className="tabular">{signed(tt!.pnl)}</span>} sub="元，已實現＋未實現（含股利；未賣出的部位尚未扣賣出成本）" />
              <Stat i={1} label="總報酬率" value={tt!.return_pct === null ? "—" : <Signed v={tt!.return_pct}>{pct(tt!.return_pct)}</Signed>}
                sub={`總投入成本 ${nt(tt!.cost)} 元`} />
              <Stat i={2} label="持有中市值" value={<span className="tabular">{nt(tt!.open_value)}</span>}
                sub={tt!.as_of ? `${tt!.open_count} 檔・以 ${tt!.as_of} 收盤價計` : "目前沒有持有中的部位"} />
              <Stat i={3} label="已實現損益" value={<Signed v={tt!.realized_pnl}>{signed(tt!.realized_pnl)}</Signed>}
                sub={`已賣出 ${tt!.closed_count} 筆`} />
            </div>

            <Card title={`持有中（${openT.length}）`} subtitle="未實現損益 = 最新收盤市值 ＋ 已領股利 − 買進成本（含買進手續費）；賣出手續費與證交稅在模擬賣出時才扣">
              {openT.length === 0 ? <Empty>目前沒有持有中的部位。</Empty> :
                <TradeTable trades={openT} selected={selected} onSelect={setPicked} reload={reload} />}
            </Card>
            {closedT.length > 0 && (
              <Card title={`已賣出（${closedT.length}）`}>
                <TradeTable closed trades={closedT} selected={selected} onSelect={setPicked} reload={reload} />
              </Card>
            )}

            {selected !== null && <TradeDetail id={selected} version={version} />}
          </>)}
        </div>
      </div>
    </div>
  );
}
