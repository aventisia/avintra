import { Node } from "@xyflow/react";

type LegacySelectableData = {
  selectedAgent?: { [key: string]: string };
  selectedBlock?: { [key: string]: string };
};

/**
 * Converts graphs saved before the Block concept was removed. A blockNode
 * becomes a callAgentNode pointing at the same flow, and a callAgentNode that
 * only carries the legacy selectedBlock gets it moved to selectedAgent.
 * The legacy key is dropped so stored graphs converge on re-save. New saves
 * never contain blockNode, so this only fires for legacy graphs.
 */
export const normalizeLegacySubFlowNodes = (nodes: Node[]): Node[] =>
  nodes.map((node) => {
    const data = (node?.data ?? {}) as LegacySelectableData;
    if (node?.type === "blockNode") {
      const next = { ...(node.data ?? {}) } as LegacySelectableData;
      const selectedAgent = next.selectedAgent ?? next.selectedBlock;
      delete next.selectedBlock;
      return {
        ...node,
        type: "callAgentNode",
        data: selectedAgent === undefined ? next : { ...next, selectedAgent },
      };
    }
    if (node?.type === "callAgentNode" && data.selectedBlock) {
      const next = { ...(node.data ?? {}) } as LegacySelectableData;
      delete next.selectedBlock;
      return {
        ...node,
        data: data.selectedAgent ? next : { ...next, selectedAgent: data.selectedBlock },
      };
    }
    return node;
  });
