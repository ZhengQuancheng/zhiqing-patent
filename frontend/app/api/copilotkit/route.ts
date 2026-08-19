import { createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";

import { COPILOTKIT_BASE_PATH, copilotRuntime } from "@/lib/copilot-runtime";

// Compatibility endpoint for clients that fall back to CopilotKit's
// single-route protocol when runtime discovery was interrupted once.
const handler = createCopilotRuntimeHandler({
  runtime: copilotRuntime,
  basePath: COPILOTKIT_BASE_PATH,
  mode: "single-route",
});

export const GET = handler;
export const POST = handler;
export const OPTIONS = handler;
export const dynamic = "force-dynamic";
