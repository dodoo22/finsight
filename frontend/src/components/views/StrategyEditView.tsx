"use client";

import { use } from "react";
import { StrategyBuilder } from "@/components/rules/StrategyBuilder";
import { ErrorBox, Loading } from "@/components/ui";
import { useApi } from "@/lib/hooks";
import type { StrategySummary } from "@/lib/types";

export function StrategyEditView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data, error } = useApi<StrategySummary>(`/api/strategies/${id}`);
  if (error) return <div className="p-6"><ErrorBox>{error}</ErrorBox></div>;
  if (!data) return <div className="p-6"><Loading /></div>;
  return <StrategyBuilder key={data.id} initial={data} />;
}
