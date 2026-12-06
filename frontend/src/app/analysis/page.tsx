import { Suspense } from "react";
import { AnalysisView } from "@/components/views/AnalysisView";

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6 text-[13px] text-ink-3">載入中…</div>}>
      <AnalysisView />
    </Suspense>
  );
}
