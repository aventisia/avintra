// @vitest-environment jsdom
import { FlowTypesEnum } from "@avplatform/ui/enums/flow-types-enum";
import { act, createElement } from "react";
import { Root, createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useImportFlow } from "../useImportFlow.hook";

const {
  toast,
  getFlowToLoad,
  saveFlow,
  insertFlow,
  isFlowNameAvailable,
  invalidateQueries,
  readFlowImportFile,
} = vi.hoisted(() => ({
  toast: { error: vi.fn(), success: vi.fn() },
  getFlowToLoad: vi.fn(),
  saveFlow: vi.fn(),
  insertFlow: vi.fn(),
  isFlowNameAvailable: vi.fn(),
  invalidateQueries: vi.fn(),
  readFlowImportFile: vi.fn(),
}));

vi.mock("@avplatform/ui/sonner", () => ({ toast }));

vi.mock("@avplatform/ui/utils", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@avplatform/ui/utils")>();
  return { ...actual, getMutationErrorMessage: (error: unknown) => String(error) };
});

vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ invalidateQueries }),
}));

vi.mock("axios", () => ({ isAxiosError: () => false }));

vi.mock("react-router-dom", () => ({ useMatch: () => null }));

vi.mock("@/features/01-build/flow-builder", () => ({
  getFlowToLoad,
  saveFlow,
}));

vi.mock("@/features/01-build/flows-table/apis/flows-table-apis", () => ({
  insertFlow,
  isFlowNameAvailable,
}));

vi.mock("@/features/01-build/flows-table/utils/flow-import.util", async (importOriginal) => {
  const actual =
    await importOriginal<typeof import("@/features/01-build/flows-table/utils/flow-import.util")>();
  return { ...actual, readFlowImportFile };
});

const importedPayload = {
  name: "Parent agent",
  type: FlowTypesEnum.Agent,
  description: "",
  canvas: {
    nodes: [
      {
        id: "node-call",
        type: "callAgentNode",
        data: {
          label: "Billing agent",
          name: "CallAgentActivity",
          selectedAgent: { id: "source-version", flowId: "source-flow" },
          inputs: [{ key: "InvoiceId", value: "INV-1" }],
          outputs: [],
        },
      },
    ],
    edges: [],
    viewport: { x: 0, y: 0, zoom: 1 },
  },
  flowVariablesObject: [],
};

let container: HTMLDivElement;
let root: Root;

const Harness = () => {
  const { handleFileChange } = useImportFlow();
  return createElement("input", {
    type: "file",
    "data-testid": "import-file",
    onChange: handleFileChange,
  });
};

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  for (const mock of [
    toast.error,
    toast.success,
    getFlowToLoad,
    saveFlow,
    insertFlow,
    isFlowNameAvailable,
    invalidateQueries,
    readFlowImportFile,
  ]) {
    mock.mockReset();
  }
  readFlowImportFile.mockResolvedValue(importedPayload);
  isFlowNameAvailable.mockResolvedValue({ data: { result: true } });
  insertFlow.mockResolvedValue({ data: { id: "created-agent" } });
  getFlowToLoad.mockResolvedValue({ data: { versionId: "version-1" } });
  saveFlow.mockResolvedValue(undefined);
  invalidateQueries.mockResolvedValue(undefined);
});

afterEach(() => {
  act(() => {
    root.unmount();
  });
  container.remove();
});

const startImport = async () => {
  act(() => {
    root.render(createElement(Harness));
  });
  const input = container.querySelector("input") as HTMLInputElement;
  Object.defineProperty(input, "files", {
    configurable: true,
    value: [new File(["{}"], "parent.json", { type: "application/json" })],
  });
  await act(async () => {
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
};

describe("useImportFlow", () => {
  it("toasts the unlinked Call Agent nodes after importing", async () => {
    await startImport();
    await vi.waitFor(() => expect(toast.success).toHaveBeenCalledTimes(2));

    expect(saveFlow).toHaveBeenCalledTimes(1);
    const saved = saveFlow.mock.calls[0]?.[0] as { reactFlowObject: string };
    const savedNode = JSON.parse(saved.reactFlowObject).nodes[0] as {
      data: Record<string, unknown>;
    };
    expect(savedNode.data).not.toHaveProperty("selectedAgent");
    expect(savedNode.data).toMatchObject({
      label: "Billing agent",
      inputs: [{ key: "InvoiceId", value: "INV-1" }],
    });
    expect(toast.success).toHaveBeenNthCalledWith(1, "Imported agent Parent agent");
    expect(toast.success).toHaveBeenNthCalledWith(
      2,
      "Select an agent for Call Agent node: Billing agent.",
    );
    expect(toast.error).not.toHaveBeenCalled();
  });

  it("keeps the single success toast when no Call Agent reference was dropped", async () => {
    readFlowImportFile.mockResolvedValue({
      ...importedPayload,
      canvas: {
        ...importedPayload.canvas,
        nodes: [{ id: "node-action", type: "actionNode", data: { label: "Send email" } }],
      },
    });
    await startImport();
    await vi.waitFor(() => expect(toast.success).toHaveBeenCalledTimes(1));

    expect(toast.success).toHaveBeenCalledWith("Imported agent Parent agent");
    expect(toast.success).toHaveBeenCalledTimes(1);
  });
});
