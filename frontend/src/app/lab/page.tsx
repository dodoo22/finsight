import { Suspense } from "react";
import { LabView } from "@/components/views/LabView";

export default function Page() {
  return (
    <Suspense fallback={<div className="p-6 text-[14px] text-ink-3">載入中…</div>}>
      <LabView />
    </Suspense>
  );
}
