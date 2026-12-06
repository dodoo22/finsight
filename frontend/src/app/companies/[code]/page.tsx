import { Suspense } from "react";
import { CompanyView } from "@/components/views/CompanyView";

export default function Page({ params }: { params: Promise<{ code: string }> }) {
  return (
    <Suspense fallback={<div className="p-6 text-[13px] text-ink-3">載入中…</div>}>
      <CompanyView params={params} />
    </Suspense>
  );
}
