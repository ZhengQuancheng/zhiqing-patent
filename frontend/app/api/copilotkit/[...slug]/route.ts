import { createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";

import { COPILOTKIT_BASE_PATH, copilotRuntime } from "@/lib/copilot-runtime";

const handler = createCopilotRuntimeHandler({
  runtime: copilotRuntime,
  basePath: COPILOTKIT_BASE_PATH,
});

export const GET = handler;
export const POST = handler;
export const OPTIONS = handler;
export const dynamic = "force-dynamic";
