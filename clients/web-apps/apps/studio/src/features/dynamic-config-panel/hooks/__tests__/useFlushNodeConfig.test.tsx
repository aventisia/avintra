// @vitest-environment jsdom
import { act } from "react";
import { Root, createRoot } from "react-dom/client";
import { FieldValues, UseFormReturn, useForm } from "react-hook-form";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { NodeDataType } from "@/types/node-data-type";

import { useDynamicConfigPanelStore } from "../../stores/dcp-store";
import { useFlushNodeConfig } from "../useFlushNodeConfig";

const { updateNodeDataIO, updateFlowVariablesObject } = vi.hoisted(() => ({
  updateNodeDataIO: vi.fn(),
  updateFlowVariablesObject: vi.fn(),
}));

vi.mock("../useUpdateNodeDataIO", () => ({
  useUpdateNodeDataIO: () => ({ updateNodeDataIO, updateFlowVariablesObject }),
}));

vi.mock("@avplatform/ui/sonner", () => ({
  toast: { error: vi.fn(), info: vi.fn(), success: vi.fn() },
}));

type AgentLike = Record<string, string>;
type Extras = {
  selectAgent?: AgentLike | null;
  selectModel?: AgentLike | null;
};

type HarnessProps = {
  initialValues?: FieldValues;
  extrasOverride?: Extras;
  isLabelDirty?: boolean;
};

let container: HTMLDivElement;
let root: Root;
let formRef: UseFormReturn<FieldValues> | undefined;
let flushRef: (() => Promise<void>) | undefined;

const Harness = ({
  initialValues = { selectAgent: null },
  extrasOverride,
  isLabelDirty = false,
}: HarnessProps) => {
  const form = useForm<FieldValues>({ defaultValues: initialValues });
  const watchedAgent = form.watch("selectAgent");
  formRef = form;
  const extras = extrasOverride ?? {
    selectAgent: (watchedAgent as AgentLike | null | undefined) ?? null,
  };
  const { flushNow } = useFlushNodeConfig({
    form,
    nodeId: "node-1",
    nodeUniqueName: "CallAgentActivity",
    inputKeys: [],
    outputKeys: [],
    isLabelDirty,
    extras,
  });
  flushRef = flushNow;
  return null;
};

const renderHarness = (props: HarnessProps = {}) => {
  act(() => {
    root.render(<Harness {...props} />);
  });
};

const flush = async () => {
  await act(async () => {
    await flushRef?.();
  });
};

const oldAgent = {
  id: "old-version",
  flowId: "old-flow",
  name: "Old agent",
  versionNumber: 1,
};
const newAgent = {
  id: "new-version",
  flowId: "new-flow",
  name: "New agent",
  versionNumber: 2,
};
const oldAgentFullDto = {
  ...oldAgent,
  versionNumber: 1,
  description: "Stored full search DTO",
};

const setPriorNode = (overrides: Partial<NodeDataType> = {}) => {
  useDynamicConfigPanelStore.setState({
    nodeId: "node-1",
    nodeData: {
      type: "callAgentNode",
      name: "CallAgentActivity",
      label: "Old agent",
      ...overrides,
    },
  });
};

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  formRef = undefined;
  flushRef = undefined;
  updateNodeDataIO.mockClear();
  updateFlowVariablesObject.mockClear();
  useDynamicConfigPanelStore.setState({
    nodeId: undefined,
    nodeData: undefined,
    nodeLabel: undefined,
    isFormDirty: false,
  });
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
});

describe("useFlushNodeConfig selector gate", () => {
  it("leaves a clean open and close unchanged across normalized and full DTO shapes", async () => {
    setPriorNode({ selectedAgent: oldAgentFullDto as unknown as AgentLike });
    renderHarness({ initialValues: { selectAgent: oldAgent } });

    expect(formRef?.formState.isDirty).toBe(false);
    await flush();

    expect(updateNodeDataIO).not.toHaveBeenCalled();
    expect(updateFlowVariablesObject).not.toHaveBeenCalled();
  });

  it("commits a newly picked agent even when the form was reset clean", async () => {
    setPriorNode({ selectedAgent: oldAgentFullDto as unknown as AgentLike });
    renderHarness({ initialValues: { selectAgent: oldAgent } });

    act(() => {
      formRef?.reset({ selectAgent: newAgent });
    });
    expect(formRef?.formState.isDirty).toBe(false);
    await flush();

    expect(updateNodeDataIO).toHaveBeenCalledWith("node-1", [], [], undefined, newAgent, undefined);
  });

  it("commits a cleared agent as null instead of dropping it as no extra", async () => {
    setPriorNode({ selectedAgent: oldAgentFullDto as unknown as AgentLike });
    renderHarness({ initialValues: { selectAgent: null } });

    await flush();

    expect(updateNodeDataIO).toHaveBeenCalledWith("node-1", [], [], undefined, null, undefined);
  });

  it("does not commit when an imported Call Agent node has no selection yet", async () => {
    setPriorNode();
    renderHarness({ initialValues: { selectAgent: null } });

    await flush();

    expect(updateNodeDataIO).not.toHaveBeenCalled();
  });

  it("still commits selector-only model changes from other forms", async () => {
    const priorModel = { provider: "openai", model: "gpt-4o" };
    const nextModel = { provider: "openai", model: "o3" };
    setPriorNode({ selectedModel: priorModel });
    renderHarness({
      initialValues: {},
      extrasOverride: { selectModel: nextModel },
    });

    await flush();

    expect(updateNodeDataIO).toHaveBeenCalledWith(
      "node-1",
      [],
      [],
      undefined,
      undefined,
      nextModel,
    );
  });
});
