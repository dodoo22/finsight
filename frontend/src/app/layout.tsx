import type { Metadata } from "next";
import { Suspense } from "react";
import { Shell } from "@/components/layout/Shell";
import { TopBar } from "@/components/layout/TopBar";
import { APPEARANCE_SCRIPT, CompareProvider, MetaProvider } from "@/lib/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "FinSight｜個人化財報分析與決策支援",
  description: "以使用者自訂財報準則為核心的分析系統",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    // data-theme / data-palette are set before paint by the inline script, so the server markup differs
    <html lang="zh-Hant" data-theme="light" data-palette="pastel" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: APPEARANCE_SCRIPT }} />
      </head>
      <body>
        <Shell>
          <MetaProvider>
            <CompareProvider>
              <div className="flex h-screen flex-col overflow-hidden">
                <Suspense fallback={<header className="h-[72px]" />}>
                  <TopBar />
                </Suspense>
                <main className="thin-scroll min-h-0 flex-1 overflow-y-auto">
                  <Suspense fallback={<div className="p-6 text-[13px] text-ink-3">載入中…</div>}>{children}</Suspense>
                </main>
              </div>
            </CompareProvider>
          </MetaProvider>
        </Shell>
      </body>
    </html>
  );
}
