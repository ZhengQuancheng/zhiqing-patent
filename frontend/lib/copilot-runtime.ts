import { HttpAgent } from "@ag-ui/client";
import { CopilotRuntime } from "@copilotkit/runtime/v2";

export const COPILOTKIT_BASE_PATH = "/api/copilotkit";

const agnoUrl = process.env.AGNO_URL ?? "http://127.0.0.1:8000/agui";

export const copilotRuntime = new CopilotRuntime({
  agents: {
    patent_writer: new HttpAgent({ url: agnoUrl }),
  },
});
