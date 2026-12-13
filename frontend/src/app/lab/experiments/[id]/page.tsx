import { Suspense } from "react";
import { ExperimentPage } from "@/components/views/ExperimentPage";

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<div className="p-6 text-[14px] text-ink-3">載入中…</div>}>
      <ExperimentPage params={params} />
    </Suspense>
  );
}
