import { FlowTypesEnum } from "@avplatform/ui/enums/flow-types-enum";
import { describe, expect, it } from "vitest";

import { AgentsAssistDto } from "@/features/04-assist/my-agents";
import { AssistChatDto } from "@/features/04-assist/my-chats/dtos/assist-chat.dto";

import { buildAssignedRows } from "../assigned-agent-rows.util";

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

describe("buildAssignedRows", () => {
  it("lists every assigned automation version with the run of that version", () => {
    const rows = buildAssignedRows({
      assignedAgents: [
        assignedAgent({
          id: "version-a1",
          refId: "flow-a",
          name: "Agent A",
          versionNumber: 1,
        }),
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
    expect(rows.find((row) => row.id === "version-a1")).toMatchObject({
      versionNumber: 1,
      run: { kind: "automation", versionId: "version-a1", versionNumber: 1 },
    });
    expect(rows.find((row) => row.id === "version-a2")?.run).toMatchObject({
      kind: "automation",
      versionId: "version-a2",
      versionNumber: 2,
      status: "Running",
      jobId: "job-1",
    });
  });

  it("lists every shared chat and voice version with the matching run kind", () => {
    const rows = buildAssignedRows({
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
      ],
    });

    expect(rows).toHaveLength(3);
    expect(rows.find((row) => row.id === "chat-b1")?.run).toMatchObject({
      kind: "chat",
      versionId: "chat-b1",
    });
    expect(rows.find((row) => row.id === "chat-b2")?.run).toMatchObject({
      kind: "chat",
      versionId: "chat-b2",
    });
    expect(rows.find((row) => row.id === "voice-c1")?.run).toMatchObject({
      kind: "voice",
      versionId: "voice-c1",
    });
  });

  it("keeps one row for a version assigned to more than one machine", () => {
    const rows = buildAssignedRows({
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

    expect(rows).toHaveLength(1);
    expect(rows[0].id).toBe("version-f1");
  });

  it("ignores chat and voice entries in the assigned automation source", () => {
    const rows = buildAssignedRows({
      assignedAgents: [
        assignedAgent({
          id: "chat-b1",
          refId: "flow-b",
          name: "Chat B",
          versionNumber: 1,
          type: FlowTypesEnum.ChatAgent,
        }),
        assignedAgent({
          id: "version-a1",
          refId: "flow-a",
          name: "Agent A",
          versionNumber: 1,
        }),
      ],
      sharedChatAgents: [],
    });

    expect(rows).toHaveLength(1);
    expect(rows[0].id).toBe("version-a1");
  });

  it("marks every row as version-only and outside Build", () => {
    const rows = buildAssignedRows({
      assignedAgents: [
        assignedAgent({ id: "version-a1", refId: "flow-a", name: "Agent A", versionNumber: 1 }),
      ],
      sharedChatAgents: [
        sharedChatAgent({
          id: "chat-b1",
          name: "Chat B",
          versionNumber: 1,
          flowType: FlowTypesEnum.ChatAgent,
        }),
      ],
    });

    expect(rows).toHaveLength(2);
    expect(rows.every((row) => row.hasStudioLink === false)).toBe(true);
    expect(rows.every((row) => row.isPublished === false)).toBe(true);
  });
});
