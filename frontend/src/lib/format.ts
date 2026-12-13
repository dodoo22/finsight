export function fmt(v: number | null | undefined, unit?: string | null, digits?: number): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  switch (unit) {
    case "percent":
      return `${v.toFixed(digits ?? 1)}%`;
    case "times":
      return `${v.toFixed(digits ?? 2)} 倍`;
    case "twd_k":
      return fmtAmount(v);
    case "twd":
      return `${v.toFixed(digits ?? 2)} 元`;
    case "shares_k":
      return `${Math.round(v).toLocaleString()} 千股`;
    case "days":
      return `${v.toFixed(digits ?? 1)} 天`;
    default:
      return Math.abs(v) >= 1000 ? Math.round(v).toLocaleString() : v.toFixed(digits ?? 2);
  }
}

/** Amounts are stored in 千元; show 億元 for readability. */
export function fmtAmount(vThousand: number): string {
  const yi = vThousand / 1e5; // 1 億 = 100,000 千元
  if (Math.abs(yi) >= 1) return `${yi.toLocaleString(undefined, { maximumFractionDigits: 1 })} 億`;
  return `${Math.round(vThousand).toLocaleString()} 千元`;
}

export function fmtNumberShort(v: number | null, unit?: string | null): string {
  if (v === null || v === undefined) return "";
  if (unit === "twd_k") return `${(v / 1e5).toFixed(0)}億`;
  if (unit === "percent") return `${v.toFixed(0)}%`;
  return v.toFixed(1);
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return `${d.getFullYear()}/${String(d.getMonth() + 1).padStart(2, "0")}/${String(d.getDate()).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

export const UNIT_LABEL: Record<string, string> = { percent: "%", times: "倍", twd_k: "千元", twd: "元", shares_k: "千股", days: "天" };

export const CLASS_LABEL: Record<string, string> = {
  full: "完全符合", partial: "部分符合", insufficient: "資料不足", fail: "不符合",
};

export const SOURCE_LABEL: Record<string, string> = {
  simulated: "模擬資料（非真實財務數據）",
  finmind: "FinMind（真實財報資料）",
};
export const sourceLabel = (key: string) => SOURCE_LABEL[key] ?? key;
