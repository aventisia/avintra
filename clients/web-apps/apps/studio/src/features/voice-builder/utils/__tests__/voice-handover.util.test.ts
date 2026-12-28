import { describe, expect, it } from "vitest";

import type { AgentTableDto } from "../../dtos/agent-table.dto";
import {
  getManagerTargetsFromFlowObject,
  getUnpublishedManagerNames,
  getVoiceAgentOptions,
  normalizeManagerTargets,
  syncManagerAgents,
} from "../voice-handover.util";

const CURRENT_FLOW_ID = "current-flow";

const voiceAgent = (
  overrides: Partial<AgentTableDto> & Pick<AgentTableDto, "id" | "refId">,
): AgentTableDto => ({
  name: null,
  type: "VoiceAgent",
  isPublished: true,
  isArchived: false,
  ...overrides,
});

describe("getVoiceAgentOptions", () => {
  it("lists other published and unpublished Voice agents once per flow, sorted by name", () => {
    const options = getVoiceAgentOptions(
      [
        voiceAgent({ id: "voice-b-v2", refId: "voice-b", name: "Billing" }),
        voiceAgent({ id: "voice-a-v1", refId: "voice-a", name: "Accounts" }),
        voiceAgent({ id: "chat-v1", refId: "chat", name: "Chat", type: "ChatAgent" }),
        voiceAgent({ id: "current-v1", refId: CURRENT_FLOW_ID, name: "Current" }),
        voiceAgent({ id: "draft-v1", refId: "draft", name: "Draft", isPublished: false }),
        voiceAgent({ id: "draft-published-v2", refId: "draft", name: "Draft", isPublished: true }),
        voiceAgent({
          id: "archived-v1",
          refId: "archived",
          name: "Archived",
          isArchived: true,
        }),
        voiceAgent({ id: "voice-b-v1", refId: "voice-b", name: "Billing" }),
      ],
      CURRENT_FLOW_ID,
    );

    expect(options).toEqual([
      { id: "voice-a", name: "Accounts", isPublished: true },
      { id: "voice-b", name: "Billing", isPublished: true },
      { id: "draft", name: "Draft", isPublished: true },
    ]);
  });

  it("keeps an unpublished flow unpublished when no published version is present", () => {
    const options = getVoiceAgentOptions(
      [voiceAgent({ id: "draft-v1", refId: "draft", name: "Draft", isPublished: false })],
      CURRENT_FLOW_ID,
    );

    expect(options).toEqual([{ id: "draft", name: "Draft", isPublished: false }]);
  });

  it("falls back to the flow id when an agent has no name", () => {
    const options = getVoiceAgentOptions(
      [voiceAgent({ id: "voice-a-v1", refId: "voice-a" })],
      CURRENT_FLOW_ID,
    );

    expect(options).toEqual([{ id: "voice-a", name: "voice-a", isPublished: true }]);
  });

  it("returns no options before the agents load", () => {
    expect(getVoiceAgentOptions(undefined, CURRENT_FLOW_ID)).toEqual([]);
  });
});

describe("normalizeManagerTargets", () => {
  it("keeps the array, trims duplicates, and caps at ten", () => {
    expect(normalizeManagerTargets([" manager-a ", "manager-b", "manager-a"], "")).toEqual([
      "manager-a",
      "manager-b",
    ]);

    expect(
      normalizeManagerTargets(["a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k"], ""),
    ).toEqual(["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"]);
  });

  it("falls back to the legacy single target when the array is absent or empty", () => {
    expect(normalizeManagerTargets(undefined, "legacy-manager")).toEqual(["legacy-manager"]);
    expect(normalizeManagerTargets([], "legacy-manager")).toEqual(["legacy-manager"]);
  });

  it("returns no targets when neither key is set", () => {
    expect(normalizeManagerTargets(undefined, "")).toEqual([]);
    expect(normalizeManagerTargets([], undefined)).toEqual([]);
  });
});

describe("manager target helpers", () => {
  it("names the selected agents that are unpublished", () => {
    const options = getVoiceAgentOptions(
      [
        voiceAgent({ id: "voice-a-v1", refId: "voice-a", name: "Accounts" }),
        voiceAgent({ id: "draft-v1", refId: "draft", name: "Draft", isPublished: false }),
      ],
      CURRENT_FLOW_ID,
    );

    expect(getUnpublishedManagerNames(options, ["voice-a", "draft"])).toEqual(["Draft"]);
  });

  it("reads manager targets from a saved Voice AI node", () => {
    const graph = {
      nodes: [
        {
          type: "aiNode",
          data: {
            name: "CreateVoiceAIAgent",
            inputs: [
              { key: "__ManagerAgents__Voice", value: ["a", "b"] },
              { key: "__ManagerAgent__Voice", value: "legacy" },
            ],
          },
        },
      ],
    };

    expect(getManagerTargetsFromFlowObject(JSON.stringify(graph))).toEqual(["a", "b"]);
    expect(getManagerTargetsFromFlowObject(undefined)).toEqual([]);

    const withOtherNode = {
      nodes: [
        {
          type: "actionNode",
          data: {
            name: "SomeOtherNode",
            inputs: [{ key: "__ManagerAgents__Voice", value: ["wrong"] }],
          },
        },
        ...graph.nodes,
      ],
    };
    expect(getManagerTargetsFromFlowObject(JSON.stringify(withOtherNode))).toEqual(["a", "b"]);
  });

  it("mirrors the first id into the legacy key", () => {
    const values: Record<string, unknown> = {
      __ManagerAgents__Voice: ["a", "b"],
      __ManagerAgent__Voice: "old",
    };
    syncManagerAgents(values);
    expect(values.__ManagerAgents__Voice).toEqual(["a", "b"]);
    expect(values.__ManagerAgent__Voice).toBe("a");
  });
});
