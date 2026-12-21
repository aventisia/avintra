// @vitest-environment jsdom
import { act } from "react";
import { Root, createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useDynamicConfigPanelStore } from "@/features/dynamic-config-panel/stores/dcp-store";
import { NodeDataType } from "@/types/node-data-type";

import { DCPDialog } from "../DCPDialog";

const { panelState, clearAllFiles, mounts } = vi.hoisted(() => ({
  panelState: {
    openPanel: vi.fn(),
    closePanel: vi.fn(),
    panels: {} as Record<string, { isOpen?: boolean }>,
  },
  clearAllFiles: vi.fn(),
  mounts: [] as string[],
}));

vi.mock("@avplatform/ui/lib", () => ({
  cn: (...values: unknown[]) => values.filter(Boolean).join(" "),
}));

vi.mock("@avplatform/ui/stores", () => ({
  useAlertDialogStore: (selector: (state: { isAlertDialogOpen: boolean }) => unknown) =>
    selector({ isAlertDialogOpen: false }),
}));

vi.mock("react-hotkeys-hook", () => ({ useHotkeys: vi.fn() }));

vi.mock("@/components/panel/components/Panel", async () => {
  const React = await import("react");
  return {
    Panel: ({ children }: { children?: React.ReactNode }) =>
      React.createElement(React.Fragment, null, children),
  };
});

vi.mock("@/components/panel/stores/panel-store", () => ({
  usePanelStore: (selector: (state: typeof panelState) => unknown) => selector(panelState),
}));

vi.mock("@/features/call-agent/CallAgentConfigForm", async () => {
  const { useEffect } = await import("react");
  const { useDynamicConfigPanelStore } =
    await import("@/features/dynamic-config-panel/stores/dcp-store");
  const CallAgentForm = () => {
    useEffect(() => {
      mounts.push(useDynamicConfigPanelStore.getState().nodeId ?? "");
    }, []);
    return null;
  };
  return { default: CallAgentForm };
});

vi.mock("@/features/execute-flow/components/ClearRunResultsPanel", () => ({
  CANVAS_NODE_DETAIL_PANEL_ID: "canvas-node-detail",
}));

vi.mock("@/features/file-viewer/components/FileViewer", () => ({ default: () => null }));

vi.mock("@/features/file-viewer/stores/file-list-store", () => ({
  useLocalFileStore: (selector: (state: { clearAllFiles: typeof clearAllFiles }) => unknown) =>
    selector({ clearAllFiles }),
}));

vi.mock("@/features/react-flow/utils/single-node-agent-flow.util", () => ({
  isSingleNodeAgentFlow: () => false,
}));

vi.mock("@/stores/react-flow-ext-store", () => {
  const useReactFlowExtStore = Object.assign(
    (selector: (state: { flowType: undefined; nodes: unknown[] }) => unknown) =>
      selector({ flowType: undefined, nodes: [] }),
    {
      getState: () => ({ nodes: [] }),
      subscribe: () => () => undefined,
    },
  );
  return { useReactFlowExtStore };
});

vi.mock("@/stores/variable-selector-store", () => ({
  useVariableSelectorStore: Object.assign(
    (selector: (state: { isOpen: boolean }) => unknown) => selector({ isOpen: false }),
    { getState: () => ({ isOpen: false }) },
  ),
}));

vi.mock("@/features/dynamic-config-panel", async () => {
  const { useDynamicConfigPanelStore } =
    await import("@/features/dynamic-config-panel/stores/dcp-store");
  return {
    DCPForm: () => null,
    useDCPNavigationGuard: () => async (callback: () => void) => {
      callback();
    },
    useDynamicConfigPanelStore,
  };
});

vi.mock("../DCPDialogHeader", () => ({ default: () => null }));

const nodeData = (label: string): NodeDataType => ({
  type: "callAgentNode",
  name: "CallAgentActivity",
  label,
  inputs: [],
  outputs: [],
  selectedAgent: { id: `version-${label}`, flowId: `flow-${label}`, name: label },
});

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  mounts.length = 0;
  panelState.openPanel.mockReset();
  panelState.closePanel.mockReset();
  clearAllFiles.mockReset();
  useDynamicConfigPanelStore.setState({
    showDialog: true,
    showViewer: false,
    nodeId: "node-a",
    nodeData: nodeData("A"),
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
  });
});

describe("DCPDialog Call Agent form", () => {
  it("remounts the Call Agent form when the open node switches", () => {
    act(() => {
      root.render(<DCPDialog />);
    });
    expect(mounts).toEqual(["node-a"]);

    act(() => {
      useDynamicConfigPanelStore.setState({
        nodeId: "node-b",
        nodeData: nodeData("B"),
      });
    });

    expect(mounts).toEqual(["node-a", "node-b"]);
  });
});
