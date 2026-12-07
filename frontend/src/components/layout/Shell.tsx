"use client";

import { MotionConfig } from "motion/react";
import type { ReactNode } from "react";
import { AppearanceProvider } from "@/lib/providers";

/** Client-side shell: appearance (theme / palette) and the motion policy (honours reduced-motion). */
export function Shell({ children }: { children: ReactNode }) {
  return (
    <AppearanceProvider>
      <MotionConfig reducedMotion="user">
        <div className="mesh" aria-hidden="true"><i /><i /><i /></div>
        {children}
      </MotionConfig>
    </AppearanceProvider>
  );
}
