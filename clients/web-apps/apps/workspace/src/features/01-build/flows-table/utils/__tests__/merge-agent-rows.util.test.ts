import { FlowTypesEnum } from "@avplatform/ui/enums/flow-types-enum";
import { describe, expect, it } from "vitest";

import { AgentsAssistDto } from "@/features/04-assist/my-agents";
import { AssistChatDto } from "@/features/04-assist/my-chats/dtos/assist-chat.dto";
import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

import { AccessTypeEnum } from "../../constants/access-type-enum";
import { AgentRow } from "../../types/agent-row.type";
import { mergeAgentRows } from "../merge-agent-rows.util";

const buildRow = (
  overrides: Partial<AgentRow> & Pick<AgentRow, "id" | "name" | "type" | "versionNumber">,
): AgentRow => ({
  accessType: AccessTypeEnum.View,
  accessLevel: ResourceAccessTypeEnum.View,
  isTenantWideAccess: false,
  isPublished: true,
  isArchived: false,
  ...overrides,
});

const assignedAgent = (
  overrides: Partial<AgentsAssistDto> & Pick<AgentsAssistDto, "id" | "refId" | "versionNumber">,
): AgentsAssistDto => ({
  tenantId: "tenant-1",
  machineId: "machine-1",
  name: "Agent",
  status: "Offline",
  isDisabled: false,
  createdBy: "author",
  createdOn: new Date("2026-01-01T00:00:00Z"),
  lastModifiedBy: "author",
  lastModifiedOn: new Date("2026-01-01T00:00:00Z"),
  createdByUserInitials: "A",
  isAssigned: true,
  type: FlowTypesEnum.Agent,
  ...overrides,
});

const sharedChatAgent = (
  overrides: Partial<AssistChatDto> &
    Pick<AssistChatDto, "id" | "name" | "versionNumber" | "flowType">,
): AssistChatDto => ({
  isArchived: false,
  conversations: [],
  ...overrides,
});

describe("mergeAgentRows", () => {
  it("lists every assigned automation version and runs the version on its own row", () => {
    const rows = mergeAgentRows({
      buildRows: [
        buildRow({ id: "flow-a", name: "Agent A", type: FlowTypesEnum.Agent, versionNumber: 2 }),
      ],
      assignedAgents: [
        assignedAgent({ id: "version-a1", refId: "flow-a", name: "Agent A", versionNumber: 1 }),
        assignedAgent({
          id: "version-a2",
          refId: "flow-a",
          name: "Agent A",
          versionNumber: 2,
          status: "Running",
          jobId: "job-1",
        }),
      ],
      sharedChatAgents: [],
    });

    expect(rows).toHaveLength(2);
    expect(rows.find((row) => row.id === "flow-a")?.run).toMatchObject({
      kind: "automation",
      versionId: "version-a2",
      versionNumber: 2,
      status: "Running",
      jobId: "job-1",
    });
    expect(rows.find((row) => row.id === "version-a1")).toMatchObject({
      versionNumber: 1,
      hasStudioLink: false,
      run: { kind: "automation", versionId: "version-a1", versionNumber: 1 },
    });
    expect(new Set(rows.map((row) => row.id)).size).toBe(rows.length);
  });

  it("keeps the latest Build row without a run when only an older version is assigned", () => {
    const rows = mergeAgentRows({
      buildRows: [
        buildRow({ id: "flow-d", name: "Agent D", type: FlowTypesEnum.Agent, versionNumber: 3 }),
      ],
      assignedAgents: [
        assignedAgent({ id: "version-d2", refId: "flow-d", name: "Agent D", versionNumber: 2 }),
      ],
      sharedChatAgents: [],
    });

    expect(rows.find((row) => row.id === "flow-d")?.run).toBeUndefined();
    expect(rows.find((row) => row.id === "version-d2")?.run?.versionId).toBe("version-d2");
  });

  it("lists every available chat and voice version and opens the version on its own row", () => {
    const rows = mergeAgentRows({
      buildRows: [
        buildRow({ id: "flow-b", name: "Chat B", type: FlowTypesEnum.ChatAgent, versionNumber: 2 }),
        buildRow({
          id: "flow-c",
          name: "Voice C",
          type: FlowTypesEnum.VoiceAgent,
          versionNumber: 2,
        }),
      ],
      assignedAgents: [],
      sharedChatAgents: [
        sharedChatAgent({
          id: "chat-b1",
          name: "Chat B",
          versionNumber: 1,
          flowType: FlowTypesEnum.ChatAgent,
        }),
        sharedChatAgent({
          id: "chat-b2",
          name: "Chat B",
          versionNumber: 2,
          flowType: FlowTypesEnum.ChatAgent,
        }),
        sharedChatAgent({
          id: "voice-c1",
          name: "Voice C",
          versionNumber: 1,
          flowType: FlowTypesEnum.VoiceAgent,
        }),
        sharedChatAgent({
          id: "voice-c2",
          name: "Voice C",
          versionNumber: 2,
          flowType: FlowTypesEnum.VoiceAgent,
        }),
      ],
    });

    expect(rows).toHaveLength(4);
    expect(rows.find((row) => row.id === "flow-b")?.run).toMatchObject({
      kind: "chat",
      versionId: "chat-b2",
    });
    expect(rows.find((row) => row.id === "chat-b1")).toMatchObject({
      versionNumber: 1,
      hasStudioLink: false,
      run: { kind: "chat", versionId: "chat-b1" },
    });
    expect(rows.find((row) => row.id === "flow-c")?.run).toMatchObject({
      kind: "voice",
      versionId: "voice-c2",
    });
    expect(rows.find((row) => row.id === "voice-c1")).toMatchObject({
      versionNumber: 1,
      hasStudioLink: false,
      run: { kind: "voice", versionId: "voice-c1" },
    });
    expect(new Set(rows.map((row) => row.id)).size).toBe(rows.length);
  });

  it("keeps a single Build row when neither the latest version nor an older one is assigned", () => {
    const rows = mergeAgentRows({
      buildRows: [
        buildRow({
          id: "flow-e",
          name: "Agent E",
          type: FlowTypesEnum.ChatAgent,
          versionNumber: 4,
        }),
      ],
      assignedAgents: [],
      sharedChatAgents: [],
    });

    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ id: "flow-e", versionNumber: 4, isPublished: true });
    expect(rows[0].run).toBeUndefined();
  });

  it("keeps one row for a version assigned to more than one machine", () => {
    const rows = mergeAgentRows({
      buildRows: [
        buildRow({ id: "flow-f", name: "Agent F", type: FlowTypesEnum.Agent, versionNumber: 2 }),
      ],
      assignedAgents: [
        assignedAgent({
          id: "version-f1",
          refId: "flow-f",
          name: "Agent F",
          versionNumber: 1,
          machineId: "machine-1",
        }),
        assignedAgent({
          id: "version-f1",
          refId: "flow-f",
          name: "Agent F",
          versionNumber: 1,
          machineId: "machine-2",
        }),
      ],
      sharedChatAgents: [],
    });

    expect(rows).toHaveLength(2);
    expect(rows.filter((row) => row.id === "version-f1")).toHaveLength(1);
  });
});
