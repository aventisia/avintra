import { describe, expect, it } from "vitest";

import { CHAT_AGENT_NODE_NAME } from "@/features/react-flow/utils/chat-agent-graph.util";
import { VOICE_AGENT_NODE_NAME } from "@/features/react-flow/utils/voice-agent-graph.util";

import { TEXT_AI_NODE_NAME } from "../../constants/ai-node-names.constant";
import { DCPFieldSchemaType } from "../../types/dcp-field-schema-type";
import { migrateToolApprovalsToAuto } from "../migrate-tool-approvals.util";

const toolsField = (name = "__ToolsConfig__Inferencing"): DCPFieldSchemaType => ({
  type: "tools-config-select",
  name,
  direction: "Input",
  defaultValue: [],
});

const storedTools = () => [
  {
    tool: "translate",
    credential_name: "my-cred",
    actions: [
      { action: "text", approval: "human" },
      { action: "detect", approval: "auto" },
    ],
  },
];

describe("migrateToolApprovalsToAuto", () => {
  it("migrates stored human approvals on Text AI load without mutating the input", () => {
    const stored = storedTools();
    const values = { __ToolsConfig__Inferencing: stored, Prompt: "Keep this" };

    const result = migrateToolApprovalsToAuto(
      values,
      [toolsField(), { ...toolsField("Prompt"), type: "text" }],
      TEXT_AI_NODE_NAME,
    );

    expect(result.migratedFieldNames).toEqual(["__ToolsConfig__Inferencing"]);
    expect(result.values["__ToolsConfig__Inferencing"]).toEqual([
      {
        tool: "translate",
        credential_name: "my-cred",
        actions: [
          { action: "text", approval: "auto" },
          { action: "detect", approval: "auto" },
        ],
      },
    ]);
    expect(result.values.Prompt).toBe("Keep this");
    expect(stored[0].actions[0].approval).toBe("human");
    expect(values.__ToolsConfig__Inferencing).toBe(stored);
  });

  it("migrates stored human approvals on Voice AI load", () => {
    const result = migrateToolApprovalsToAuto(
      { __ToolsConfig__Voice: storedTools() },
      [toolsField("__ToolsConfig__Voice")],
      VOICE_AGENT_NODE_NAME,
    );

    expect(result.migratedFieldNames).toEqual(["__ToolsConfig__Voice"]);
    expect(
      (result.values.__ToolsConfig__Voice as Array<{ actions: Array<{ approval: string }> }>)[0]
        .actions[0].approval,
    ).toBe("auto");
  });

  it("keeps human approvals on Chat AI where they are valid", () => {
    const values = { __ToolsConfig__Conversation: storedTools() };

    const result = migrateToolApprovalsToAuto(
      values,
      [toolsField("__ToolsConfig__Conversation")],
      CHAT_AGENT_NODE_NAME,
    );

    expect(result.migratedFieldNames).toEqual([]);
    expect(result.values).toBe(values);
    expect(
      (
        result.values.__ToolsConfig__Conversation as Array<{ actions: Array<{ approval: string }> }>
      )[0].actions[0].approval,
    ).toBe("human");
  });

  it("leaves already automatic tools untouched", () => {
    const values = {
      __ToolsConfig__Inferencing: [
        { tool: "translate", actions: [{ action: "text", approval: "auto" }] },
      ],
    };

    const result = migrateToolApprovalsToAuto(values, [toolsField()], TEXT_AI_NODE_NAME);

    expect(result.migratedFieldNames).toEqual([]);
    expect(result.values).toBe(values);
  });
});
