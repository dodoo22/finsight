import { Suspense } from "react";
import { StrategyEditView } from "@/components/views/StrategyEditView";

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<div className="p-6 text-[13px] text-ink-3">載入中…</div>}>
      <StrategyEditView params={params} />
    </Suspense>
  );
}
