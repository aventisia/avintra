// @vitest-environment jsdom
import { act } from "react";
import { Root, createRoot } from "react-dom/client";
import { FieldValues, UseFormReturn } from "react-hook-form";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import textConfig from "../../constants/custom-config-json/ai-config-json/CreateInferencingAIAgent.json";
import voiceConfig from "../../constants/custom-config-json/ai-config-json/CreateVoiceAIAgent.json";
import { useDynamicConfigPanelStore } from "../../stores/dcp-store";
import { useDefineDCPForm } from "../useDefineDCPForm";

const { getNodeConfigMock, updateNodeDataIO, updateFlowVariablesObject } = vi.hoisted(() => ({
  getNodeConfigMock: vi.fn(),
  updateNodeDataIO: vi.fn(),
  updateFlowVariablesObject: vi.fn(),
}));

vi.mock("@/features/dynamic-config-panel", async () => {
  const { generateZodSchema, withVoiceAgentEngineRefinement } =
    await import("../../utils/generate-zod-schema");
  const { getDefaultValuesForForm } = await import("../../utils/get-default-values-for-form");
  const { useDynamicConfigPanelStore: store } = await import("../../stores/dcp-store");
  return {
    generateZodSchema,
    getDefaultValuesForForm,
    getNodeConfig: (...args: unknown[]) => getNodeConfigMock(...args),
    useDynamicConfigPanelStore: store,
    withVoiceAgentEngineRefinement,
  };
});

vi.mock("../useUpdateNodeDataIO", () => ({
  useUpdateNodeDataIO: () => ({ updateNodeDataIO, updateFlowVariablesObject }),
}));

vi.mock("@avplatform/ui/sonner", () => ({
  toast: { error: vi.fn(), info: vi.fn(), success: vi.fn() },
}));

const storedTools = [
  {
    tool: "translate",
    credential_name: "translation-credential",
    actions: [
      { action: "text", approval: "human" },
      { action: "detect", approval: "auto" },
    ],
  },
];

let container: HTMLDivElement;
let root: Root;
let formRef: UseFormReturn<FieldValues> | undefined;
let flushRef: (() => Promise<void>) | undefined;
let formReadyRef: boolean | undefined;

const Harness = () => {
  const { form, flushNow, isFormReady } = useDefineDCPForm();
  formRef = form as unknown as UseFormReturn<FieldValues>;
  flushRef = flushNow;
  formReadyRef = isFormReady;
  return null;
};

const renderHarness = async () => {
  act(() => {
    root.render(<Harness />);
  });
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
};

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  formRef = undefined;
  flushRef = undefined;
  formReadyRef = undefined;
  getNodeConfigMock.mockReset();
  updateNodeDataIO.mockClear();
  updateFlowVariablesObject.mockClear();
  getNodeConfigMock.mockResolvedValue({ ...textConfig, errorHandling: "none" });
  useDynamicConfigPanelStore.setState({
    showDialog: true,
    nodeId: "node-1",
    nodeData: {
      type: "aiNode",
      name: "CreateInferencingAIAgent",
      label: "Text AI",
      inputs: [
        { key: "__Prompt__Inferencing", value: "Translate Hello to French" },
        { key: "__ToolsConfig__Inferencing", value: storedTools },
      ],
      outputs: [],
    },
    nodeLabel: "Text AI",
    isFormDirty: false,
  });
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
  useDynamicConfigPanelStore.setState({
    showDialog: false,
    nodeId: undefined,
    nodeData: undefined,
    nodeLabel: undefined,
    isFormDirty: false,
  });
});

describe("useDefineDCPForm tool approval migration", () => {
  it("migrates loaded Text AI human approvals to automatic, marks the form dirty and saves them", async () => {
    await renderHarness();

    expect(formReadyRef).toBe(true);
    expect(getNodeConfigMock).toHaveBeenCalledWith("CreateInferencingAIAgent");
    expect(formRef?.getValues("__ToolsConfig__Inferencing")).toEqual([
      {
        tool: "translate",
        credential_name: "translation-credential",
        actions: [
          { action: "text", approval: "auto" },
          { action: "detect", approval: "auto" },
        ],
      },
    ]);
    expect(formRef?.formState.isDirty).toBe(true);

    await act(async () => {
      await flushRef?.();
    });

    expect(updateNodeDataIO).toHaveBeenCalledTimes(1);
    const [nodeId, inputs, outputs, nodeLabel, selectedAgent, selectedModel] =
      updateNodeDataIO.mock.calls[0];
    expect(nodeId).toBe("node-1");
    expect(nodeLabel).toBe("Text AI");
    expect(selectedAgent).toBeUndefined();
    expect(selectedModel).toBeUndefined();
    expect(outputs).toEqual([{ key: "Result", value: { value: "Result", enabled: true } }]);
    const savedInputs = inputs as Array<{ key: string; value: unknown }>;
    expect(savedInputs.find((input) => input.key === "__Prompt__Inferencing")?.value).toBe(
      "Translate Hello to French",
    );
    expect(savedInputs.find((input) => input.key === "__ToolsConfig__Inferencing")?.value).toEqual([
      {
        tool: "translate",
        credential_name: "translation-credential",
        actions: [
          { action: "text", approval: "auto" },
          { action: "detect", approval: "auto" },
        ],
      },
    ]);
  });

  it("migrates loaded Voice AI human approvals without dirtying the form", async () => {
    getNodeConfigMock.mockResolvedValue({ ...voiceConfig, errorHandling: "none" });
    useDynamicConfigPanelStore.setState({
      nodeId: "voice-node-1",
      nodeData: {
        type: "aiNode",
        name: "CreateVoiceAIAgent",
        label: "Voice AI",
        inputs: [{ key: "__ToolsConfig__Voice", value: storedTools }],
        outputs: [],
      },
      nodeLabel: "Voice AI",
      isFormDirty: false,
    });

    await renderHarness();

    expect(formReadyRef).toBe(true);
    expect(getNodeConfigMock).toHaveBeenCalledWith("CreateVoiceAIAgent");
    expect(formRef?.getValues("__ToolsConfig__Voice")).toEqual([
      {
        tool: "translate",
        credential_name: "translation-credential",
        actions: [
          { action: "text", approval: "auto" },
          { action: "detect", approval: "auto" },
        ],
      },
    ]);
    expect(formRef?.formState.isDirty).toBe(false);
    expect(useDynamicConfigPanelStore.getState().isFormDirty).toBe(false);

    await act(async () => {
      await flushRef?.();
    });

    expect(updateNodeDataIO).not.toHaveBeenCalled();
  });
});
