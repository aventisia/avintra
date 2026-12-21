// @vitest-environment jsdom
import { act } from "react";
import { Root, createRoot } from "react-dom/client";
import { UseFormReturn } from "react-hook-form";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useDynamicConfigPanelStore } from "@/features/dynamic-config-panel/stores/dcp-store";

import { useCallAgentForm } from "../useCallAgentForm";

const { getFlowToLoad, committedAgent } = vi.hoisted(() => ({
  getFlowToLoad: vi.fn(),
  committedAgent: {
    id: "old-version",
    flowId: "old-flow",
    name: "Old agent",
    versionNumber: 1,
  },
}));

vi.mock("@/features/react-flow/apis/react-flow-apis", () => ({
  getFlowToLoad,
}));

vi.mock("@/features/dynamic-config-panel", async () => {
  const [
    { useDynamicConfigPanelStore },
    { generateZodSchema },
    { getDefaultValuesForForm },
    { isSameSelectedAgent },
  ] = await Promise.all([
    import("@/features/dynamic-config-panel/stores/dcp-store"),
    import("@/features/dynamic-config-panel/utils/generate-zod-schema"),
    import("@/features/dynamic-config-panel/utils/get-default-values-for-form"),
    import("@/features/dynamic-config-panel/utils/selected-agent-identity.util"),
  ]);
  return {
    useDynamicConfigPanelStore,
    generateZodSchema,
    getDefaultValuesForForm,
    isSameSelectedAgent,
  };
});

vi.mock("../useGetSelectedAgentData", () => ({
  useGetSelectedAgentData: () => ({
    getSelectedAgentData: () => committedAgent,
  }),
}));

const nextAgent = {
  id: "new-version",
  flowId: "new-flow",
  name: "New agent",
  versionNumber: 2,
};
const asStoredAgent = (agent: Record<string, unknown>) => agent as Record<string, string>;
const nodeConfig = [
  { type: "text", name: "Query", direction: "Input", defaultValue: "", label: "Query" },
];

let container: HTMLDivElement;
let root: Root;
let formRef: UseFormReturn<Record<string, unknown>> | undefined;

const Harness = () => {
  const { form, nodeConfig: loadedConfig } = useCallAgentForm();
  formRef = form as unknown as UseFormReturn<Record<string, unknown>>;
  return <p>{loadedConfig.length}</p>;
};

const renderHarness = () => {
  act(() => {
    root.render(<Harness />);
  });
};

const setSelectedAgent = async (value: unknown) => {
  await act(async () => {
    formRef?.setValue("selectAgent", value);
  });
  await act(async () => {
    await Promise.resolve();
  });
};

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  formRef = undefined;
  getFlowToLoad.mockReset();
  getFlowToLoad.mockResolvedValue({
    data: { inputOutputObject: JSON.stringify(nodeConfig) },
  });
  useDynamicConfigPanelStore.setState({
    nodeId: "node-1",
    nodeData: {
      type: "callAgentNode",
      name: "CallAgentActivity",
      label: "Old agent",
      selectedAgent: asStoredAgent(committedAgent),
      inputs: [],
      outputs: [],
    },
    nodeLabel: "Old agent",
    isFormDirty: false,
  });
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
});

describe("useCallAgentForm selected-agent dirty state", () => {
  it("keeps reporting unsaved changes after the picked agent's IO loads and resets the form", async () => {
    renderHarness();
    expect(useDynamicConfigPanelStore.getState().isFormDirty).toBe(false);

    await setSelectedAgent(nextAgent);

    expect(getFlowToLoad).toHaveBeenCalledWith("new-flow", "new-version");
    expect(container.textContent).toBe("1");
    expect(formRef?.getValues("selectAgent")).toEqual(nextAgent);
    expect(formRef?.formState.isDirty).toBe(false);
    expect(useDynamicConfigPanelStore.getState().isFormDirty).toBe(true);

    act(() => {
      useDynamicConfigPanelStore.getState().setNodeData({
        ...useDynamicConfigPanelStore.getState().nodeData!,
        selectedAgent: asStoredAgent(nextAgent),
      });
    });

    expect(useDynamicConfigPanelStore.getState().isFormDirty).toBe(false);
  });
});
