// @vitest-environment jsdom
import { act } from "react";
import { Root, createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { useReactFlowExtStore } from "@/stores/react-flow-ext-store";

import { useDynamicConfigPanelStore } from "../../stores/dcp-store";
import { useUpdateNodeDataIO } from "../useUpdateNodeDataIO";

const oldAgent = { id: "old-version", flowId: "old-flow", name: "Old agent" };
const newAgent = { id: "new-version", flowId: "new-flow", name: "New agent" };
const inputs = [{ key: "Query", value: "hello" }];
const outputs = [{ key: "Result", value: { value: "done", enabled: true } }];

type HookResult = ReturnType<typeof useUpdateNodeDataIO>;

let container: HTMLDivElement;
let root: Root;
let hookRef: HookResult | undefined;

const Harness = () => {
  hookRef = useUpdateNodeDataIO();
  return null;
};

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  hookRef = undefined;
  useReactFlowExtStore.setState({
    nodes: [
      {
        id: "node-1",
        type: "callAgentNode",
        position: { x: 0, y: 0 },
        data: { label: "Old agent", inputs: [], outputs: [], selectedAgent: oldAgent },
      },
    ],
    flowVariablesObject: [],
  });
  useDynamicConfigPanelStore.setState({
    nodeId: "node-1",
    nodeData: {
      type: "callAgentNode",
      name: "CallAgentActivity",
      label: "Old agent",
      inputs: [],
      outputs: [],
      selectedAgent: oldAgent,
    },
    nodeLabel: "Old agent",
  });
  act(() => {
    root.render(<Harness />);
  });
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
});

describe("useUpdateNodeDataIO selectors", () => {
  it("writes the picked agent to the canvas store and the panel baseline", () => {
    act(() => {
      hookRef?.updateNodeDataIO("node-1", inputs, outputs, "New agent", newAgent);
    });

    expect(useDynamicConfigPanelStore.getState().nodeData).toMatchObject({
      label: "New agent",
      inputs,
      outputs,
      selectedAgent: newAgent,
    });
    expect(useReactFlowExtStore.getState().nodes[0]?.data).toMatchObject({
      label: "New agent",
      inputs,
      outputs,
      selectedAgent: newAgent,
    });
  });

  it("writes a cleared agent as null across both stores", () => {
    act(() => {
      hookRef?.updateNodeDataIO("node-1", inputs, outputs, undefined, null);
    });

    expect(useDynamicConfigPanelStore.getState().nodeData?.selectedAgent).toBeNull();
    expect(useReactFlowExtStore.getState().nodes[0]?.data.selectedAgent).toBeNull();
  });

  it("writes selectedModel to the canvas store and the panel baseline", () => {
    const nextModel = { provider: "openai", model: "o3" };
    act(() => {
      hookRef?.updateNodeDataIO("node-1", inputs, outputs, undefined, undefined, nextModel);
    });

    expect(useDynamicConfigPanelStore.getState().nodeData?.selectedModel).toBe(nextModel);
    expect(useReactFlowExtStore.getState().nodes[0]?.data.selectedModel).toBe(nextModel);
  });
});
