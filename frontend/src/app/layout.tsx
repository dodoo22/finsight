import type { Metadata } from "next";
import { Suspense } from "react";
import { Sidebar } from "@/components/layout/Sidebar";
import { CompareProvider, MetaProvider } from "@/lib/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "FinSight｜個人化財報分析與決策支援",
  description: "以使用者自訂財報準則為核心的分析系統",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-Hant">
      <body>
        <MetaProvider>
          <CompareProvider>
            <div className="flex h-screen overflow-hidden">
              <Suspense fallback={<aside className="w-56 shrink-0 border-r border-line bg-surface" />}>
                <Sidebar />
              </Suspense>
              <main className="min-w-0 flex-1 overflow-y-auto">
                <Suspense fallback={<div className="p-6 text-[13px] text-ink-3">載入中…</div>}>{children}</Suspense>
              </main>
            </div>
          </CompareProvider>
        </MetaProvider>
      </body>
    </html>
  );
}
