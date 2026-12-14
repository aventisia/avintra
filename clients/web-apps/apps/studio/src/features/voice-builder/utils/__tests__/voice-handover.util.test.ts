import { describe, expect, it } from "vitest";

import type { AgentTableDto } from "../../dtos/agent-table.dto";
import {
  MAX_MANAGER_TARGETS,
  addManagerTarget,
  filterManagerAgentOptions,
  getManagerAgentName,
  getPublishedVoiceAgentOptions,
  getStaleManagerIds,
  normalizeManagerTargets,
  removeManagerTarget,
  replaceManagerTarget,
  syncManagerAgents,
} from "../voice-handover.util";

const CURRENT_FLOW_ID = "current-flow";

const publishedAgent = (
  overrides: Partial<AgentTableDto> & Pick<AgentTableDto, "id" | "refId">,
): AgentTableDto => ({
  name: null,
  type: "VoiceAgent",
  isPublished: true,
  isArchived: false,
  ...overrides,
});

describe("getPublishedVoiceAgentOptions", () => {
  it("lists only other published Voice agents, once per flow, sorted by name", () => {
    const options = getPublishedVoiceAgentOptions(
      [
        publishedAgent({ id: "voice-b-v2", refId: "voice-b", name: "Billing" }),
        publishedAgent({ id: "voice-a-v1", refId: "voice-a", name: "Accounts" }),
        publishedAgent({ id: "chat-v1", refId: "chat", name: "Chat", type: "ChatAgent" }),
        publishedAgent({ id: "current-v1", refId: CURRENT_FLOW_ID, name: "Current" }),
        publishedAgent({ id: "draft-v1", refId: "draft", name: "Draft", isPublished: false }),
        publishedAgent({
          id: "archived-v1",
          refId: "archived",
          name: "Archived",
          isArchived: true,
        }),
        publishedAgent({ id: "voice-b-v1", refId: "voice-b", name: "Billing" }),
      ],
      CURRENT_FLOW_ID,
    );

    expect(options).toEqual([
      { id: "voice-a", name: "Accounts" },
      { id: "voice-b", name: "Billing" },
    ]);
  });

  it("falls back to the flow id when an agent has no name", () => {
    const options = getPublishedVoiceAgentOptions(
      [publishedAgent({ id: "voice-a-v1", refId: "voice-a" })],
      CURRENT_FLOW_ID,
    );

    expect(options).toEqual([{ id: "voice-a", name: "voice-a" }]);
  });

  it("returns no options before the published agents load", () => {
    expect(getPublishedVoiceAgentOptions(undefined, CURRENT_FLOW_ID)).toEqual([]);
  });
});

describe("filterManagerAgentOptions", () => {
  const options = [
    { id: "voice-a", name: "Accounts" },
    { id: "voice-b", name: "Billing" },
  ];

  it("filters names by the typed text, ignoring case", () => {
    expect(filterManagerAgentOptions(options, " bill ")).toEqual([
      { id: "voice-b", name: "Billing" },
    ]);
  });

  it("returns every option for an empty query", () => {
    expect(filterManagerAgentOptions(options, "  ")).toEqual(options);
  });
});

describe("normalizeManagerTargets", () => {
  it("keeps the array, trims duplicates, and caps at five", () => {
    expect(normalizeManagerTargets([" manager-a ", "manager-b", "manager-a"], "")).toEqual([
      "manager-a",
      "manager-b",
    ]);

    expect(normalizeManagerTargets(["a", "b", "c", "d", "e", "f"], "")).toEqual([
      "a",
      "b",
      "c",
      "d",
      "e",
    ]);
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
  it("adds one manager without duplicates or beyond the cap", () => {
    expect(addManagerTarget([], "manager-a")).toEqual(["manager-a"]);
    expect(addManagerTarget(["manager-a"], "manager-a")).toEqual(["manager-a"]);
    expect(addManagerTarget(["a", "b", "c", "d", "e"], "f")).toHaveLength(MAX_MANAGER_TARGETS);
  });

  it("removes and replaces selected managers", () => {
    expect(removeManagerTarget(["a", "b"], "a")).toEqual(["b"]);
    expect(replaceManagerTarget(["a", "b"], 0, "c")).toEqual(["c", "b"]);
    expect(replaceManagerTarget(["a", "b"], 1, "a")).toEqual(["a", "b"]);
    expect(replaceManagerTarget(["a", "b"], 2, "c")).toEqual(["a", "b"]);
  });

  it("resolves stored manager names and flags targets that are no longer published", () => {
    const options = getPublishedVoiceAgentOptions(
      [
        publishedAgent({ id: "voice-a-v1", refId: "voice-a", name: "Accounts" }),
        publishedAgent({ id: "draft-v1", refId: "draft", name: "Draft", isPublished: false }),
      ],
      CURRENT_FLOW_ID,
    );

    expect(getManagerAgentName(options, "voice-a")).toBe("Accounts");
    expect(getManagerAgentName(options, "draft")).toBe("draft");
    expect(getStaleManagerIds(options, ["voice-a", "draft"])).toEqual(["draft"]);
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
