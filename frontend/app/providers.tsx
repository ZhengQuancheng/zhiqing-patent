"use client";

import { CopilotKit } from "@copilotkit/react-core/v2";
import "@copilotkit/react-core/v2/styles.css";

export function Providers({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <CopilotKit
      runtimeUrl="/api/copilotkit"
      credentials="include"
      defaultThrottleMs={45}
      enableInspector={false}
      showDevConsole={false}
      onError={({ error, context }) => console.error("[Patent Agent]", error, context)}
    >
      {children}
    </CopilotKit>
  );
}
