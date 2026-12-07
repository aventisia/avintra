import { FlowTypesEnum } from "@avplatform/ui/enums";
import { describe, expect, it } from "vitest";

import type { FlowsTableDto } from "@/features/flows-popover/dtos/flows-table-dto";

import { getManagerAgentOptions, getStaleManagerId } from "../voice-handover.util";

const CURRENT_FLOW_ID = "current-flow";

const flow = (
  overrides: Partial<FlowsTableDto> & Pick<FlowsTableDto, "id" | "name">,
): FlowsTableDto => ({
  type: FlowTypesEnum.VoiceAgent,
  isPublished: true,
  ...overrides,
});

describe("getManagerAgentOptions", () => {
  it("lists only other published Voice agents, sorted by name", () => {
    const options = getManagerAgentOptions(
      [
        flow({ id: "voice-b", name: "Billing" }),
        flow({ id: CURRENT_FLOW_ID, name: "Current" }),
        flow({ id: "voice-a", name: "Accounts" }),
        flow({ id: "draft", name: "Draft", isPublished: false }),
        flow({ id: "archived", name: "Archived", isArchived: true }),
        flow({ id: "chat", name: "Chat", type: FlowTypesEnum.ChatAgent }),
      ],
      CURRENT_FLOW_ID,
    );

    expect(options).toEqual([
      { id: "voice-a", name: "Accounts" },
      { id: "voice-b", name: "Billing" },
    ]);
  });

  it("returns no options before flows load", () => {
    expect(getManagerAgentOptions(undefined, CURRENT_FLOW_ID)).toEqual([]);
  });
});

describe("getStaleManagerId", () => {
  const options = [
    { id: "voice-a", name: "Accounts" },
    { id: "voice-b", name: "Billing" },
  ];

  it("returns the stored id when it matches no option", () => {
    expect(getStaleManagerId(options, "archived-flow", "none")).toBe("archived-flow");
  });

  it("returns null for an empty value, the none value, or a live option", () => {
    expect(getStaleManagerId(options, "", "none")).toBeNull();
    expect(getStaleManagerId(options, undefined, "none")).toBeNull();
    expect(getStaleManagerId(options, "none", "none")).toBeNull();
    expect(getStaleManagerId(options, "voice-a", "none")).toBeNull();
  });
});
