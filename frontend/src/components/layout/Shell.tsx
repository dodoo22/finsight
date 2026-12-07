"use client";

import { MotionConfig } from "motion/react";
import type { ReactNode } from "react";
import { SonarGrid } from "@/components/ui/sonar-grid";
import { AppearanceProvider } from "@/lib/providers";

/** Client-side shell: appearance (theme / palette) and the motion policy (honours reduced-motion). */
export function Shell({ children }: { children: ReactNode }) {
  return (
    <AppearanceProvider>
      <MotionConfig reducedMotion="user">
        <div className="mesh" aria-hidden="true"><i /><i /><i /></div>
        {/* quiet dot field with slow sonar rings behind every page (decorative, not interactive) */}
        <SonarGrid aria-hidden="true" className="sonar pointer-events-none fixed inset-0 z-[-1]"
          spacing={28} dotRadius={1.1} baseOpacity={0.16} peakOpacity={0.55} amplitude={1.4}
          ringWidth={120} speed={170} pingEvery={7} maxRings={3} pingArea={[0.2, 0.25, 0.8, 0.85]} />
        {children}
      </MotionConfig>
    </AppearanceProvider>
  );
}
