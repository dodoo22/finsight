"use client";

// One stored experiment on its own page: results first, with re-run / copy settings / export.
// Industry studies get the five-view report; other kinds keep their existing result views.

import { ArrowLeft, Copy, RotateCw } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { use } from "react";
import { CompanyDrawerProvider, JobBar, MethodNotes, ResultHeader } from "@/components/lab/common";
import { ExperimentView } from "@/components/lab/ExperimentsTab";
import { IndustryReport } from "@/components/lab/IndustryReport";
import type { IndustryData } from "@/components/lab/IndustryStudy";
import { Button, ErrorBox, Loading } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import { KIND_LABEL, useLabJob, type Experiment, type Kind } from "@/lib/lab";
import { labTabFor } from "./LabView";

export function ExperimentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const { data: exp, error } = useApi<Experiment>(`/api/lab/experiments/${id}`);
  const job = useLabJob();
  async function rerun() {
    if (!exp) return;
    const nid = await job.start(exp.kind, `${exp.name}（重新執行）`, exp.params);
    if (nid) router.push(`/lab/experiments/${nid}`);
  }
  const copyHref = (k: Kind) => `/lab?${labTabFor(k)}&copy=${id}`;
  return (
    <CompanyDrawerProvider>
      <div className="mx-auto max-w-[1500px] p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <Link href="/lab?tab=records" className="inline-flex items-center gap-1 text-[13px] text-ink-3 hover:text-ink">
            <ArrowLeft className="h-3.5 w-3.5" />實驗紀錄
          </Link>
          {exp && (
            <div className="flex items-center gap-1.5">
              <span className="mr-1 text-xs text-ink-3">{KIND_LABEL[exp.kind]}</span>
              <Button size="sm" variant="ghost" onClick={rerun} disabled={job.running} title="以相同設定重新執行（建立新的實驗紀錄）">
                <RotateCw className="h-3.5 w-3.5" />重新執行
              </Button>
              <Link href={copyHref(exp.kind)} className="inline-flex h-8 items-center gap-1 rounded-lg px-2.5 text-[13px] text-ink-2 hover:bg-well" title="把設定帶入表單後修改">
                <Copy className="h-3.5 w-3.5" />複製設定
              </Link>
            </div>
          )}
        </div>
        <div className="mb-3"><JobBar job={job.job} error={job.error} onCancel={job.cancel} /></div>
        {error && <ErrorBox>{error}</ErrorBox>}
        {!exp && !error && <Loading label="載入實驗…" />}
        {exp && exp.kind === "industry" && (
          <div className="space-y-4">
            <ResultHeader exp={exp} />
            <IndustryReport exp={exp as Experiment<IndustryData>} />
            <MethodNotes meta={exp.meta} />
          </div>
        )}
        {exp && exp.kind !== "industry" && <ExperimentView exp={exp} />}
      </div>
    </CompanyDrawerProvider>
  );
}
