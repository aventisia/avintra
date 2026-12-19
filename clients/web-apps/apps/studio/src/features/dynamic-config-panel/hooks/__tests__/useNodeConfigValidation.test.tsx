// @vitest-environment jsdom
import { act } from "react";
import { Root, createRoot } from "react-dom/client";
import { FieldValues, UseFormReturn, useForm } from "react-hook-form";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { resetNodeConfigForm } from "../../utils/node-config-validation.util";
import { useFlushNodeConfig } from "../useFlushNodeConfig";
import { useNodeConfigValidation } from "../useNodeConfigValidation.hook";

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

let container: HTMLDivElement;
let root: Root;
let formRef: UseFormReturn<FieldValues> | undefined;
let flushRef: (() => Promise<void>) | undefined;

type HarnessProps = {
  initialVariableName: string;
  nodeUniqueName?: string;
  errorField?: string;
};

const Harness = ({
  initialVariableName,
  nodeUniqueName = "SetVariableNode",
  errorField = "VariableName",
}: HarnessProps) => {
  const form = useForm<FieldValues>({
    defaultValues: { VariableName: initialVariableName, ValueToSet: "value" },
  });
  formRef = form;
  useNodeConfigValidation(form, nodeUniqueName);
  const { flushNow } = useFlushNodeConfig({
    form,
    nodeId: "node-1",
    nodeUniqueName,
    inputKeys: [],
    outputKeys: [],
    isLabelDirty: true,
  });
  flushRef = flushNow;
  const errors = form.formState.errors as Record<string, { message?: string } | undefined>;
  const error = errors[errorField]?.message;
  return <p>{error ? String(error) : ""}</p>;
};

const renderHarness = (initialVariableName: string, overrides: Partial<HarnessProps> = {}) => {
  act(() => {
    root.render(<Harness initialVariableName={initialVariableName} {...overrides} />);
  });
};

const errorText = () => container.textContent ?? "";

const setVariableName = (value: string) => {
  act(() => {
    formRef?.setValue("VariableName", value);
  });
};

const flush = async () => {
  await act(async () => {
    await flushRef?.();
  });
};

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  formRef = undefined;
  flushRef = undefined;
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
});

describe("Set Variable node config validation", () => {
  it("shows reserved and invalid name errors while typing, and clears a valid name", () => {
    renderHarness("");
    expect(errorText()).toBe("Variable Name is required");

    setVariableName("1customer");
    expect(errorText()).toBe(
      "Variable Name can contain only letters, numbers, and underscores, and must start with a letter or underscore.",
    );

    setVariableName("IsSuccess");
    expect(errorText()).toBe("'IsSuccess' is reserved and cannot be used.");

    setVariableName("issuccess");
    expect(errorText()).toBe("'issuccess' is reserved and cannot be used.");

    setVariableName("customer_name");
    expect(errorText()).toBe("");
  });

  it("keeps the error across flushNow until the name is fixed", async () => {
    renderHarness("StatusMessage");
    expect(errorText()).toBe("'StatusMessage' is reserved and cannot be used.");

    await flush();
    expect(errorText()).toBe("'StatusMessage' is reserved and cannot be used.");

    setVariableName("customer_name");
    await flush();
    expect(errorText()).toBe("");
  });

  it("restores the error for a loaded saved name after resetNodeConfigForm", () => {
    renderHarness("customer_name");
    expect(errorText()).toBe("");

    act(() => {
      resetNodeConfigForm(
        formRef!,
        { VariableName: "IsSuccess", ValueToSet: "value" },
        "SetVariableNode",
      );
    });
    expect(errorText()).toBe("'IsSuccess' is reserved and cannot be used.");
  });

  it("does not re-apply Create Job validation after the load reset", () => {
    renderHarness("", { nodeUniqueName: "CreateJobNode", errorField: "TargetFlowVersionId" });
    expect(errorText()).toBe("Agent is required");

    act(() => {
      resetNodeConfigForm(formRef!, {}, "CreateJobNode");
    });
    expect(errorText()).toBe("");
  });
});
