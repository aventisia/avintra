import type { Node } from "@xyflow/react";
import { describe, expect, it } from "vitest";

import { normalizeLegacySubFlowNodes } from "../normalize-legacy-subflow-nodes.util";

const createNode = (id: string, type: string, data: Record<string, unknown> = {}): Node => ({
  id,
  type,
  position: { x: 0, y: 0 },
  data,
});

describe("normalizeLegacySubFlowNodes", () => {
  it("converts a saved blockNode into a callAgentNode keeping the same flow", () => {
    const [converted] = normalizeLegacySubFlowNodes([
      createNode("n1", "blockNode", { selectedBlock: { id: "v1", flowId: "f1" } }),
    ]);

    expect(converted.type).toBe("callAgentNode");
    expect(converted.data.selectedAgent).toEqual({ id: "v1", flowId: "f1" });
    expect("selectedBlock" in (converted.data as Record<string, unknown>)).toBe(false);
  });

  it("keeps an existing selectedAgent when both selections are present", () => {
    const [converted] = normalizeLegacySubFlowNodes([
      createNode("n1", "blockNode", {
        selectedAgent: { id: "v2", flowId: "f2" },
        selectedBlock: { id: "v1", flowId: "f1" },
      }),
    ]);

    expect(converted.type).toBe("callAgentNode");
    expect(converted.data.selectedAgent).toEqual({ id: "v2", flowId: "f2" });
    expect("selectedBlock" in (converted.data as Record<string, unknown>)).toBe(false);
  });

  it("copies a legacy selectedBlock onto a callAgentNode missing selectedAgent", () => {
    const [converted] = normalizeLegacySubFlowNodes([
      createNode("n1", "callAgentNode", { selectedBlock: { id: "v1", flowId: "f1" } }),
    ]);

    expect(converted.type).toBe("callAgentNode");
    expect(converted.data.selectedAgent).toEqual({ id: "v1", flowId: "f1" });
    expect("selectedBlock" in (converted.data as Record<string, unknown>)).toBe(false);
  });

  it("drops a legacy selectedBlock when a callAgentNode already has selectedAgent", () => {
    const [normalized] = normalizeLegacySubFlowNodes([
      createNode("n1", "callAgentNode", {
        selectedAgent: { id: "v2", flowId: "f2" },
        selectedBlock: { id: "v1", flowId: "f1" },
      }),
    ]);

    expect(normalized.data.selectedAgent).toEqual({ id: "v2", flowId: "f2" });
    expect("selectedBlock" in (normalized.data as Record<string, unknown>)).toBe(false);
  });

  it("leaves callAgentNode and other nodes untouched", () => {
    const nodes = [
      createNode("n1", "callAgentNode", { selectedAgent: { id: "v1" } }),
      createNode("n2", "activityNode", {}),
    ];

    expect(normalizeLegacySubFlowNodes(nodes)).toEqual(nodes);
  });
});
