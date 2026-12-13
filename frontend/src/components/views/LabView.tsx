"use client";

// 策略研究（Research Lab）: historical validation, strategy comparison, condition impact, weight sensitivity,
// data quality and experiment records. All numbers come from /api/lab (computed by the backend).

import { AlertTriangle } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { BacktestTab } from "@/components/lab/BacktestTab";
import { CompanyDrawerProvider } from "@/components/lab/common";
import { CompareTab } from "@/components/lab/CompareTab";
import { ConditionsTab } from "@/components/lab/ConditionsTab";
import { ExperimentsTab } from "@/components/lab/ExperimentsTab";
import { QualityTab } from "@/components/lab/QualityTab";
import { WeightsTab } from "@/components/lab/WeightsTab";
import { ErrorBox, Loading, PageHeader, Tabs } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { Kind, LabMeta } from "@/lib/lab";

type Tab = "backtest" | "compare" | "conditions" | "weights" | "quality" | "records";
const TABS: { value: Tab; label: string }[] = [
  { value: "backtest", label: "歷史策略驗證" },
  { value: "compare", label: "多策略比較" },
  { value: "conditions", label: "條件影響分析" },
  { value: "weights", label: "權重敏感度分析" },
  { value: "quality", label: "資料品質" },
  { value: "records", label: "實驗紀錄" },
];
const KIND_TAB: Record<Kind, Tab> = { backtest: "backtest", compare: "compare", conditions: "conditions", weights: "weights", missing: "quality", industry: "compare" };

export function LabView() {
  const sp = useSearchParams();
  const router = useRouter();
  const tab = (TABS.some((t) => t.value === sp.get("tab")) ? sp.get("tab") : "backtest") as Tab;
  const openId = sp.get("exp") ? Number(sp.get("exp")) : null;
  const { data: meta, error } = useApi<LabMeta>("/api/lab/meta");
  const [copied, setCopied] = useState<{ kind: Kind; params: Record<string, unknown>; n: number } | null>(null);

  const go = (t: Tab, exp?: number | null) => router.replace(`/lab?tab=${t}${exp ? `&exp=${exp}` : ""}`, { scroll: false });
  const initial = (k: Kind) => (copied?.kind === k ? copied.params : undefined);
  const needsReal = tab !== "quality" && tab !== "records";

  return (
    <CompanyDrawerProvider>
      <div className="mx-auto max-w-[1500px] p-6">
      <PageHeader title="策略研究" description="用歷史資料檢驗自己的策略：只使用當時可取得的財報，數字全部由程式計算；相關不代表因果，也不構成投資建議。" />
      <div className="mb-6 overflow-x-auto"><Tabs value={tab} onChange={(t) => go(t)} items={TABS} /></div>
      {error && <ErrorBox>{error}</ErrorBox>}
      {!meta && !error && <Loading />}
      {meta && needsReal && !meta.real_data && (
        <div className="flex items-start gap-2 rounded-lg bg-warn-soft px-4 py-3 text-[14px] text-warn-ink">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>策略研究只使用真實財報與股價；目前使用的是模擬資料。請到 <Link className="underline" href="/settings">設定 → 資料來源</Link> 切換為 FinMind 真實資料。</span>
        </div>
      )}
      {meta && (!needsReal || meta.real_data) && (
        <>
          {copied && KIND_TAB[copied.kind] === tab && (
            <div className="mb-4 rounded-lg bg-well px-4 py-2 text-[13px] text-ink-2">已帶入實驗設定，可修改後重新執行（原實驗紀錄不受影響）。</div>
          )}
          {tab === "backtest" && <BacktestTab key={copied?.n ?? 0} meta={meta} initial={initial("backtest")} />}
          {tab === "compare" && <CompareTab key={copied?.n ?? 0} meta={meta} initial={initial("compare") ?? initial("industry")} />}
          {tab === "conditions" && <ConditionsTab key={copied?.n ?? 0} meta={meta} initial={initial("conditions")} />}
          {tab === "weights" && <WeightsTab key={copied?.n ?? 0} meta={meta} initial={initial("weights")} />}
          {tab === "quality" && <QualityTab key={copied?.n ?? 0} meta={meta} initial={initial("missing")} />}
          {tab === "records" && (
            <ExperimentsTab openId={openId} onOpenId={(id) => go("records", id)}
              onCopy={(kind, params) => { setCopied({ kind, params, n: Date.now() }); go(KIND_TAB[kind]); }} />
          )}
        </>
      )}
      </div>
    </CompanyDrawerProvider>
  );
}
