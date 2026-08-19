import assert from "node:assert/strict";
import test from "node:test";
import type { ToolCall } from "@ag-ui/core";

import {
  collectApprovalToolCalls,
  collectApprovalToolCallPlacements,
  getToolCallDisplay,
} from "./approval-tool-calls";

function approvalToolCall(id: string, argumentsJson: string): ToolCall {
  return {
    id,
    type: "function",
    function: {
      name: "run_workspace_bash",
      arguments: argumentsJson,
    },
  };
}

test("keeps one rendered approval card when AG-UI snapshots repeat a tool call id", () => {
  const streamingSnapshot = approvalToolCall("call-1", '{"command":"npm install"}');
  const completedSnapshot = approvalToolCall("call-1", '{"command":"npm install"}');

  const result = collectApprovalToolCalls([
    { toolCalls: [streamingSnapshot] },
    { toolCalls: [completedSnapshot] },
  ]);

  assert.equal(result.length, 1);
  assert.equal(result[0]?.id, "call-1");
});

test("keeps the latest snapshot because it contains the most complete arguments", () => {
  const result = collectApprovalToolCalls([
    { toolCalls: [approvalToolCall("call-1", '{"command":"npm')] },
    { toolCalls: [approvalToolCall("call-1", '{"command":"npm install"}')] },
  ]);

  assert.equal(result.length, 1);
  assert.equal(result[0]?.function.arguments, '{"command":"npm install"}');
});

test("places a duplicated streaming tool call at its first chronological message", () => {
  const placements = collectApprovalToolCallPlacements([
    {},
    { toolCalls: [approvalToolCall("call-1", '{"command":"npm')] },
    {},
    { toolCalls: [approvalToolCall("call-1", '{"command":"npm test"}')] },
    { toolCalls: [approvalToolCall("call-2", '{"command":"npm run lint"}')] },
  ]);

  assert.deepEqual(
    placements.map(({ messageIndex, toolCall }) => ({
      messageIndex,
      id: toolCall.id,
      arguments: toolCall.function.arguments,
    })),
    [
      {
        messageIndex: 1,
        id: "call-1",
        arguments: '{"command":"npm test"}',
      },
      {
        messageIndex: 4,
        id: "call-2",
        arguments: '{"command":"npm run lint"}',
      },
    ]
  );
});

test("does not put a receiving placeholder in the command block", () => {
  assert.deepEqual(getToolCallDisplay("inProgress", undefined, undefined), {});
});

test("shows the completed command and its decoded output", () => {
  assert.deepEqual(
    getToolCallDisplay(
      "complete",
      "npm test",
      JSON.stringify("Tests passed\n2 tests")
    ),
    {
      command: "npm test",
      output: "Tests passed\n2 tests",
    }
  );
});
