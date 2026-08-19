import type { ToolCall } from "@ag-ui/core";

const APPROVAL_TOOL_NAMES = new Set([
  "download_external_skill",
  "run_workspace_bash",
]);

type MessageWithToolCalls = {
  toolCalls?: ToolCall[];
};

export type ApprovalToolCallPlacement = {
  messageIndex: number;
  toolCall: ToolCall;
};

export type ToolCallDisplay = {
  command?: string;
  output?: string;
};

export function collectApprovalToolCallPlacements(
  messages: readonly MessageWithToolCalls[]
): ApprovalToolCallPlacement[] {
  const placementsById = new Map<string, ApprovalToolCallPlacement>();

  messages.forEach((message, messageIndex) => {
    for (const toolCall of message.toolCalls ?? []) {
      if (!APPROVAL_TOOL_NAMES.has(toolCall.function.name)) continue;

      const previous = placementsById.get(toolCall.id);
      placementsById.set(toolCall.id, {
        // Keep the card where the call first entered the conversation, while
        // replacing its streaming snapshot with the latest complete arguments.
        messageIndex: previous?.messageIndex ?? messageIndex,
        toolCall,
      });
    }
  });

  return [...placementsById.values()];
}

export function getToolCallDisplay(
  status: "inProgress" | "executing" | "complete",
  command: string | undefined,
  result: string | undefined
): ToolCallDisplay {
  if (status === "inProgress") return {};

  const display: ToolCallDisplay = {};
  if (command?.trim()) display.command = command;
  if (status !== "complete" || !result?.trim()) return display;

  let decoded: unknown = result;
  for (let pass = 0; pass < 2 && typeof decoded === "string"; pass += 1) {
    try {
      decoded = JSON.parse(decoded);
    } catch {
      break;
    }
  }

  if (
    decoded &&
    typeof decoded === "object" &&
    "accepted" in decoded &&
    typeof (decoded as { accepted?: unknown }).accepted === "boolean"
  ) {
    return display;
  }

  if (typeof decoded === "string") {
    if (decoded.trim()) display.output = decoded;
  } else if (decoded !== null && decoded !== undefined) {
    display.output = JSON.stringify(decoded, null, 2);
  }

  return display;
}

export function collectApprovalToolCalls(
  messages: readonly MessageWithToolCalls[]
): ToolCall[] {
  return collectApprovalToolCallPlacements(messages).map(({ toolCall }) => toolCall);
}
