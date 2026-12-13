"use client";

// 策略研究（Research Lab）, organised by what the researcher wants to do. Results of every run open on their own page
// (/lab/experiments/[id]). All numbers come from /api/lab (computed by the backend).

import { AlertTriangle } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { BacktestTab } from "@/components/lab/BacktestTab";
import { CompanyDrawerProvider } from "@/components/lab/common";
import { CompareTab } from "@/components/lab/CompareTab";
import { ConditionsTab } from "@/components/lab/ConditionsTab";
import { ExperimentsTab } from "@/components/lab/ExperimentsTab";
import { IndustryStudy } from "@/components/lab/IndustryStudy";
import { QualityTab } from "@/components/lab/QualityTab";
import { WeightsTab } from "@/components/lab/WeightsTab";
import { ErrorBox, Loading, PageHeader, Tabs } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { Experiment, Kind, LabMeta } from "@/lib/lab";

type Tab = "validate" | "compare" | "industry" | "diagnose" | "records";
type Sub = "conditions" | "weights" | "quality";
const TABS: { value: Tab; label: string; hint: string }[] = [
  { value: "validate", label: "驗證單一策略", hint: "在多個歷史選股日套用一個策略，看排名與後續表現的關係、入選組合的報酬。" },
  { value: "compare", label: "比較多個策略", hint: "同一個選股日、同一份資料，比較多個策略或指標在全市場的入選名單與後續表現。" },
  { value: "industry", label: "探索產業差異", hint: "在各研究產業內分別計算排名、相關與投資組合，比較同一組策略與指標在不同產業的表現。" },
  { value: "diagnose", label: "診斷與改良策略", hint: "找出哪些條件、權重或缺失資料影響結果；只產生分析，不會自動修改策略。" },
  { value: "records", label: "實驗紀錄", hint: "每次執行都會保存完整設定與結果，可查看、重新執行、複製設定、比較與匯出。" },
];
const SUBS: { value: Sub; label: string }[] = [
  { value: "conditions", label: "條件影響分析" }, { value: "weights", label: "權重敏感度分析" }, { value: "quality", label: "資料品質" },
];
const KIND_PLACE: Record<Kind, { tab: Tab; sub?: Sub }> = {
  backtest: { tab: "validate" }, compare: { tab: "compare" }, industry: { tab: "industry" },
  conditions: { tab: "diagnose", sub: "conditions" }, weights: { tab: "diagnose", sub: "weights" }, missing: { tab: "diagnose", sub: "quality" },
};
/** query string of the form that creates experiments of this kind */
export const labTabFor = (k: Kind) => { const p = KIND_PLACE[k]; return `tab=${p.tab}${p.sub ? `&sub=${p.sub}` : ""}`; };
// links from before the reorganisation keep working
const LEGACY: Record<string, { tab: Tab; sub?: Sub }> = {
  backtest: { tab: "validate" }, conditions: { tab: "diagnose", sub: "conditions" }, weights: { tab: "diagnose", sub: "weights" },
  quality: { tab: "diagnose", sub: "quality" },
};

function place(sp: URLSearchParams): { tab: Tab; sub: Sub } {
  const raw = sp.get("tab") ?? "validate";
  const legacy = LEGACY[raw];
  const tab = legacy?.tab ?? (TABS.some((t) => t.value === raw) ? (raw as Tab) : "validate");
  const s = legacy?.sub ?? sp.get("sub");
  return { tab, sub: (SUBS.some((x) => x.value === s) ? s : "conditions") as Sub };
}

function Redirect({ to }: { to: string }) {
  const router = useRouter();
  useEffect(() => { router.replace(to); }, [router, to]);
  return <Loading label="開啟實驗…" />;
}

export function LabView() {
  const sp = useSearchParams();
  const router = useRouter();
  const { tab, sub } = place(sp);
  const legacyOpen = sp.get("exp");
  const copyId = sp.get("copy");
  const { data: meta, error } = useApi<LabMeta>("/api/lab/meta");
  const copied = useApi<Experiment>(copyId ? `/api/lab/experiments/${copyId}` : null);

  const go = (t: Tab, s?: Sub) => router.replace(`/lab?tab=${t}${t === "diagnose" ? `&sub=${s ?? sub}` : ""}`, { scroll: false });
  const open = (id: number) => router.push(`/lab/experiments/${id}`);
  // settings copied from a stored experiment, used once as the form's starting point
  const initial = (k: Kind) => (copied.data?.kind === k ? copied.data.params : undefined);
  const formKey = copied.data ? `copy-${copied.data.id}` : "new";
  const needsReal = tab !== "records" && !(tab === "diagnose" && sub === "quality");
  const hint = TABS.find((t) => t.value === tab)!.hint;

  if (legacyOpen) return <Redirect to={`/lab/experiments/${legacyOpen}`} />;
  return (
    <CompanyDrawerProvider>
      <div className="mx-auto max-w-[1500px] p-6">
      <PageHeader title="策略研究" description="用歷史資料檢驗自己的策略：只使用當時可取得的財報，數字全部由程式計算；相關不代表因果，也不構成投資建議。" />
      <div className="mb-2 overflow-x-auto"><Tabs value={tab} onChange={(t) => go(t)} items={TABS.map(({ value, label }) => ({ value, label }))} /></div>
      <p className="mb-5 text-[12.5px] text-ink-3">{hint}</p>
      {tab === "diagnose" && <div className="mb-5"><Tabs small value={sub} onChange={(s) => go("diagnose", s)} items={SUBS} /></div>}
      {error && <ErrorBox>{error}</ErrorBox>}
      {!meta && !error && <Loading />}
      {copyId && !copied.data && !copied.error && <Loading label="載入實驗設定…" />}
      {meta && needsReal && !meta.real_data && (
        <div className="flex items-start gap-2 rounded-lg bg-warn-soft px-4 py-3 text-[14px] text-warn-ink">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>策略研究只使用真實財報與股價；目前使用的是模擬資料。請到 <Link className="underline" href="/settings">設定 → 資料來源</Link> 切換為 FinMind 真實資料。</span>
        </div>
      )}
      {meta && (!needsReal || meta.real_data) && (!copyId || copied.data || copied.error) && (
        <>
          {copied.data && KIND_PLACE[copied.data.kind].tab === tab && (
            <div className="mb-4 rounded-lg bg-well px-4 py-2 text-[13px] text-ink-2">已帶入實驗 #{copied.data.id}「{copied.data.name}」的設定，可修改後重新執行（原實驗紀錄不受影響）。</div>
          )}
          {tab === "validate" && <BacktestTab key={formKey} meta={meta} initial={initial("backtest")} onOpen={open} />}
          {tab === "compare" && <CompareTab key={formKey} meta={meta} initial={initial("compare")} onOpen={open} />}
          {tab === "industry" && <IndustryStudy key={formKey} meta={meta} initial={initial("industry")} onOpen={open} />}
          {tab === "diagnose" && sub === "conditions" && <ConditionsTab key={formKey} meta={meta} initial={initial("conditions")} onOpen={open} />}
          {tab === "diagnose" && sub === "weights" && <WeightsTab key={formKey} meta={meta} initial={initial("weights")} onOpen={open} />}
          {tab === "diagnose" && sub === "quality" && <QualityTab key={formKey} meta={meta} initial={initial("missing")} onOpen={open} />}
          {tab === "records" && <ExperimentsTab onOpenId={open} onCopy={(kind, id) => router.push(`/lab?${labTabFor(kind)}&copy=${id}`)} />}
        </>
      )}
      </div>
    </CompanyDrawerProvider>
  );
}
