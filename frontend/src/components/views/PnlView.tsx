"use client";

import { ArrowDownRight, ArrowUpRight, Search } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { PriceChart } from "@/components/charts";
import { Badge, Card, cn, Empty, ErrorBox, Field, Input, Loading, PageHeader, Stat, Tabs } from "@/components/ui";
import { useApi, useDebounced } from "@/lib/hooks";

interface Co { code: string; name: string; industry: string }
interface DivEvent { type: "cash" | "stock"; date: string; per_share: number; period: string; pay_date?: string | null; shares: number; amount?: number; shares_added?: number }
interface Pnl {
  company: { code: string; name: string; industry: string; market: string };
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

function yearsAgo(n: number) {
  const d = new Date();
  d.setFullYear(d.getFullYear() - n);
  return d.toISOString().slice(0, 10);
}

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

export function PnlView() {
  const params = useSearchParams();
  const router = useRouter();
  const companies = useApi<{ companies: Co[] }>("/api/companies");
  const list = useMemo(() => [...(companies.data?.companies ?? [])].sort((a, b) => a.code.localeCompare(b.code)), [companies.data]);

  const code = params.get("code") ?? (list.find((c) => c.code === "2330") ?? list[0])?.code ?? "";
  const setCode = (c: string) => router.replace(`/pnl?code=${c}`, { scroll: false });
  const [buy, setBuy] = useState(() => yearsAgo(3));
  const [sell, setSell] = useState("");
  const [mode, setMode] = useState<"amount" | "shares">("amount");
  const [amount, setAmount] = useState("100000");
  const [shares, setShares] = useState("1000");
  const [fees, setFees] = useState(true);
  const [divs, setDivs] = useState(true);

  const qty = mode === "amount" ? `amount=${Number(amount) || 0}` : `shares=${Math.floor(Number(shares) || 0)}`;
  const query = code && buy ? `/api/companies/${code}/pnl?buy=${buy}${sell ? `&sell=${sell}` : ""}&${qty}&fees=${fees}&dividends=${divs}` : null;
  const path = useDebounced(query, 350);
  const { data, error, loading } = useApi<Pnl>(path);
  const r = data; // useApi keeps the previous result visible while the next one loads

  const up = (r?.pnl ?? 0) >= 0;
  return (
    <div className="mx-auto max-w-[1500px] p-6">
      <PageHeader title="損益試算"
        description="假設過去某一天買進、持有到某一天，用真實歷史股價與股利，算出這筆投資的損益。" />

      <div className="grid gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
        <Card title="試算條件" className="self-start lg:sticky lg:top-2" bodyClassName="space-y-4">
          <Field label="公司">
            {companies.data ? <CompanyPicker companies={list} value={code} onChange={setCode} /> : <Input disabled placeholder="載入中…" />}
          </Field>
          <Field label="買進日期">
            <Input type="date" value={buy} min={r?.price_range.first} max={r?.price_range.last} onChange={(e) => setBuy(e.target.value)} />
          </Field>
          <div className="-mt-2 flex flex-wrap gap-1.5">
            {[1, 3, 5].map((n) => (
              <button key={n} type="button" onClick={() => setBuy(yearsAgo(n))}
                className={cn("rounded-full px-2.5 py-1 text-[12px] font-semibold transition-colors",
                  buy === yearsAgo(n) ? "bg-pill text-on-pill" : "bg-well text-ink-2 hover:text-ink")}>{n} 年前</button>
            ))}
            {r && (
              <button type="button" onClick={() => setBuy(r.price_range.first)}
                className={cn("rounded-full px-2.5 py-1 text-[12px] font-semibold transition-colors",
                  buy === r.price_range.first ? "bg-pill text-on-pill" : "bg-well text-ink-2 hover:text-ink")}>最早</button>
            )}
          </div>
          <Field label="賣出日期" hint={sell ? undefined : `未指定時以最新收盤價${r ? `（${r.price_range.last}）` : ""}計算`}>
            <div className="flex gap-2">
              <Input type="date" className="flex-1" value={sell} min={buy} max={r?.price_range.last} onChange={(e) => setSell(e.target.value)} />
              {sell && <button type="button" onClick={() => setSell("")} className="rounded-full px-3 text-[12px] font-semibold text-ink-2 hover:bg-well">最新</button>}
            </div>
          </Field>
          <div className="space-y-2">
            <span className="text-[12px] font-semibold text-ink-3">投入方式</span>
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
            <p className="text-[12px] text-ink-3">{mode === "amount" ? "依買進當天收盤價換算成整股（可含零股）。" : "1 張 = 1,000 股，也可輸入零股。"}</p>
          </div>
          <div className="space-y-2 border-t border-line pt-3 text-[14px]">
            <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={fees} onChange={(e) => setFees(e.target.checked)} />計入手續費與證交稅</label>
            <label className="flex cursor-pointer items-center gap-2"><input type="checkbox" checked={divs} onChange={(e) => setDivs(e.target.checked)} />計入股利（現金與股票股利）</label>
          </div>
        </Card>

        <div className="min-w-0 space-y-4">
          {error ? (
            <ErrorBox>
              {error}
              {error.includes("模擬資料") && <> <Link href="/settings" className="font-semibold underline">前往設定</Link></>}
            </ErrorBox>
          ) : !r ? (loading || !companies.data ? <Loading label="計算中…" /> : <Empty>選擇公司與買進日期後，這裡會顯示試算結果。</Empty>) : (
            <div className={cn("space-y-4 transition-opacity", loading && "opacity-60")}>
              <div className="flex flex-wrap items-center gap-2 text-[14px]">
                <Link href={`/companies/${r.company.code}`} className="font-semibold hover:text-accent">
                  <span className="tabular text-ink-3">{r.company.code}</span> {r.company.name}
                </Link>
                <span className="text-ink-3">{r.buy.date} 買進 → {r.sell.date} 賣出</span>
                <Badge tone="outline">{r.data_source}</Badge>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <Stat tone="sky" i={0} label={up ? "預估獲利" : "預估虧損"}
                  icon={up ? <ArrowUpRight className="h-4 w-4" /> : <ArrowDownRight className="h-4 w-4" />}
                  value={<span className="tabular">{signed(r.pnl)}</span>} sub="新台幣（元），已含股利與交易成本" />
                <Stat i={1} label="總報酬率"
                  value={<span className={cn("tabular inline-flex items-center gap-1", up ? "text-good-ink" : "text-bad-ink")}>
                    {up ? <ArrowUpRight className="h-5 w-5" /> : <ArrowDownRight className="h-5 w-5" />}{pct(r.return_pct)}</span>}
                  sub={`投入成本 ${nt(r.buy.cost)} 元`} />
                <Stat i={2} label="年化報酬率"
                  value={<span className="tabular">{r.annualized_pct === null ? "—" : pct(r.annualized_pct)}</span>}
                  sub={r.annualized_pct === null ? "持有未滿一年，不年化" : "以複利換算為每年"} />
                <Stat i={3} label="持有期間" value={holding(r.holding_days)} sub={`${r.holding_days.toLocaleString("zh-TW")} 天`} />
              </div>

              <Card i={1} title="股價走勢" subtitle="陰影為持有期間；收盤價（元），未還原權息">
                <PriceChart data={r.series} buy={r.buy} sell={r.sell} />
              </Card>

              <div className="grid gap-4 xl:grid-cols-2">
                <Card i={2} title="損益明細" subtitle="金額單位：元" bodyClassName="text-[14px]">
                  <Row label="買進" sub={`${r.buy.date}・${price(r.buy.price)} 元 × ${r.buy.shares.toLocaleString("zh-TW")} 股`} value={nt(r.buy.value)} />
                  {fees && <Row label="買進手續費" value={nt(r.buy.fee)} />}
                  <Row label="投入成本" value={nt(r.buy.cost)} strong />
                  <Row label="賣出" sub={`${r.sell.date}・${price(r.sell.price)} 元 × ${r.sell.shares.toLocaleString("zh-TW")} 股`} value={nt(r.sell.value)} />
                  {fees && <Row label="賣出手續費" value={signed(-r.sell.fee)} />}
                  {fees && <Row label="證券交易稅" value={signed(-r.sell.tax)} />}
                  <Row label="賣出淨額" value={nt(r.sell.proceeds)} strong />
                  <Row label="價差損益" value={signed(r.price_pnl)} />
                  {divs && <Row label="現金股利" sub={`${r.dividends.events.filter((e) => e.type === "cash").length} 次`} value={signed(r.dividends.cash)} />}
                  <Row label="總損益" value={signed(r.pnl)} strong />
                </Card>

                <Card i={3} title="持有期間表現" bodyClassName="text-[14px]">
                  <Row label="期間最高收盤" sub={r.high.date} value={`${price(r.high.price)} 元`} />
                  <Row label="期間最低收盤" sub={r.low.date} value={`${price(r.low.price)} 元`} />
                  <Row label="最大跌幅" sub={r.max_drawdown_date ? `低點 ${r.max_drawdown_date}` : "持有期間未曾回落"} value={`${r.max_drawdown_pct.toFixed(2)}%`} />
                  {divs && (
                    <div className="mt-3">
                      <div className="mb-1.5 text-[12px] font-semibold text-ink-3">持有期間的除權息（{r.dividends.events.length} 次）</div>
                      {r.dividends.events.length === 0 ? <p className="text-[13px] text-ink-3">持有期間沒有除權息。</p> : (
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
                  )}
                </Card>
              </div>

              <div className="space-y-1 px-1 text-[12.5px] leading-relaxed text-ink-3">
                {r.notes.map((n) => <p key={n} className="text-warn-ink">・{n}</p>)}
                {r.assumptions.map((n) => <p key={n}>・{n}</p>)}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
