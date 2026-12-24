import { LoadingSpinner } from "@avplatform/ui";
import { useThemeStore } from "@avplatform/ui/stores";
import type { Edge, Node, OnSelectionChangeParams } from "@xyflow/react";
import { ReactFlow, ReactFlowProvider, useOnViewportChange, useReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { useShallow } from "zustand/react/shallow";

import { ZOOM_ANIMATION_DURATION } from "@/constants";
import { CustomEdgeTypeObj } from "@/constants/custom-edge-type-obj";
import { CustomNodeTypeObj } from "@/constants/custom-node-type-obj";
import { defaultEdgeOptions } from "@/constants/default-edge-options";
import { FlowActionLockBanner, ViewOnlyBanner } from "@/features/collaboration";
import { RemoteCursors } from "@/features/collaboration/components/RemoteCursors";
import { LockDto, LockTargetType } from "@/features/collaboration/dtos/collaboration-dtos";
import { broadcastCursorEvent } from "@/features/collaboration/hooks/useCollaboration";
import { DCPDialog } from "@/features/dynamic-config-panel";
import { useDynamicConfigPanelStore } from "@/features/dynamic-config-panel/stores/dcp-store";
import { CanvasNodeDetailPanel } from "@/features/execute-flow/components/CanvasNodeDetailPanel";
import { ClearRunResultsPanel } from "@/features/execute-flow/components/ClearRunResultsPanel";
import { useLiveExecutionStore } from "@/features/execute-flow/stores/live-execution-store";
import { SearchCommandDialog } from "@/features/search/componets";
import { useUndoRedoShortcuts } from "@/hooks/useUndoRedoShortcuts";
import { ResizablePanel, ResizablePanelGroup } from "@/react-toolkit/ui/resizable";
import { useContextMenuActionsStore } from "@/stores/context-menu-actions-store";
import { useCurrentFlowStore } from "@/stores/current-flow-store";
import { useReactFlowExtStore } from "@/stores/react-flow-ext-store";
import { useTrackSelectionStore } from "@/stores/track-selection-store";

import { useCanvasShortcuts } from "../hooks/useCanvasShortcuts.hook";
import { useConfirmDelete } from "../hooks/useConfirmDelete";
import { useOnNodeDelete } from "../hooks/useOnNodeDelete";
import "../styles/override-edge-style.css";
import "../styles/override-node-style.css";
import "../styles/override-panel-style.css";
import "../styles/remove-attribution.css";
import { getSavedViewport, saveViewport } from "../utils/viewport-persistence";
import { AutoFollowExecutingNode } from "./AutoFollowExecutingNode";
import { BackgroundExt } from "./BackgroundExt";
import { FlowBreadcrumbs } from "./FlowBreadcrumbs";
import { MiniMapExt } from "./MiniMapExt";
import { ReactFlowDialogWrapper } from "./ReactFlowDialogWrapper";
import { ReactFlowContextMenu } from "./context-menu";
import { ViewControls } from "./view-controls";

type FlowCanvasProps = {
  isLoading: boolean;
  acquireLock: (targetType: LockTargetType, targetId: string) => Promise<LockDto | null>;
  releaseLock: (lockKey: string) => Promise<void>;
};

/**
 * A custom extension of the ReactFlow component for Automation Agents and Blocks.
 */
const FlowCanvasContent = ({ isLoading, acquireLock, releaseLock }: FlowCanvasProps) => {
  const isDark = useThemeStore((state) => state.isDark);

  const {
    nodes,
    edges,
    panOnDrag,
    onNodesChange,
    onEdgesChange,
    onConnect,
    setViewport: setViewportState,
  } = useReactFlowExtStore(
    useShallow((state) => ({
      nodes: state.nodes,
      edges: state.edges,
      panOnDrag: state.panOnDrag,
      onNodesChange: state.onNodesChange,
      onEdgesChange: state.onEdgesChange,
      onConnect: state.onConnect,
      setViewport: state.setViewport,
    })),
  );

  const currentFlow = useCurrentFlowStore((state) => state.currentFlow);

  // Memoize the custom node, edges types
  const customNodeTypeObjMemo = useMemo(() => CustomNodeTypeObj, []);
  const customEdgesTypeObjMemo = useMemo(() => CustomEdgeTypeObj, []);

  useCanvasShortcuts();
  useUndoRedoShortcuts(); // Initialize keyboard shortcuts

  // Tracks the node currently locked by this user so it can be released on deselect.
  const lockedNodeIdRef = useRef<string | null>(null);

  // Used to convert screen (client) coordinates to flow coordinates for cursor sharing.
  const { screenToFlowPosition, fitView, setViewport } = useReactFlow();

  // Restore the user's viewport for this flow version after hydration.
  useEffect(() => {
    const versionId = currentFlow.versionId;
    if (!versionId) return;

    const timeout = setTimeout(() => {
      if (useCurrentFlowStore.getState().currentFlow.versionId !== versionId) return;
      const savedViewport = getSavedViewport(versionId);
      if (savedViewport) {
        setViewport(savedViewport, { duration: ZOOM_ANIMATION_DURATION });
      } else {
        fitView({ duration: ZOOM_ANIMATION_DURATION, minZoom: 1 });
      }
    }, 500);
    return () => clearTimeout(timeout);
  }, [currentFlow.versionId, fitView, setViewport]);

  // Broadcast the local cursor position (in flow space) to collaborators, throttled.
  const onPaneMouseMove = useCallback(
    (event: React.MouseEvent) => {
      const pos = screenToFlowPosition({ x: event.clientX, y: event.clientY });
      broadcastCursorEvent(pos.x, pos.y);
    },
    [screenToFlowPosition],
  );

  // Mirror the current canvas nodes into the live-execution store so the live loop index is
  // computed in a single place (the store) instead of inside every node/edge component.
  useEffect(() => {
    useLiveExecutionStore.getState().setNodes(nodes);
  }, [nodes]);

  // Collaboration: release the held node lock when the node configuration panel is
  // closed, since closing it does not necessarily clear the React Flow selection.
  const dcpShowDialog = useDynamicConfigPanelStore((state) => state.showDialog);
  const wasDialogOpenRef = useRef(dcpShowDialog);
  useEffect(() => {
    if (wasDialogOpenRef.current && !dcpShowDialog) {
      const lockedId = lockedNodeIdRef.current;
      if (lockedId) {
        releaseLock(`${currentFlow.versionId}:${LockTargetType.Node}:${lockedId}`);
        lockedNodeIdRef.current = null;
      }
    }
    wasDialogOpenRef.current = dcpShowDialog;
  }, [dcpShowDialog, releaseLock, currentFlow.versionId]);

  // Confirm delete handler
  const { onBeforeDelete } = useConfirmDelete();

  // Reconnect nodes if a middle node is deleted
  const { onNodesDelete } = useOnNodeDelete();

  // Release locks for deleted nodes.
  const handleNodesDelete = useCallback(
    (deleted: Node[]) => {
      deleted.forEach((node) => {
        if (node.id) releaseLock(`${currentFlow.versionId}:${LockTargetType.Node}:${node.id}`);
      });
      onNodesDelete(deleted);
    },
    [onNodesDelete, releaseLock, currentFlow.versionId],
  );

  // Setter functions for context menu node
  const { setSelectedNode, setSelectedEdge, setMenu } = useContextMenuActionsStore(
    useShallow((state) => ({
      setSelectedNode: state.setSelectedNode,
      setSelectedEdge: state.setSelectedEdge,
      setMenu: state.setMenu,
    })),
  );

  const reactFlowWrapper = useRef<HTMLDivElement>(null);

  const calculateMenuPosition = (event: MouseEvent | React.MouseEvent<Element, MouseEvent>) => {
    const pane = reactFlowWrapper.current?.getBoundingClientRect();
    if (!pane) return null;

    return {
      top: event.clientY < pane.height - 300 ? event.clientY - pane.top : undefined,
      left: event.clientX < pane.width - 250 ? event.clientX - pane.left : undefined,
      right: event.clientX >= pane.width - 250 ? pane.width - event.clientX + pane.left : undefined,
      bottom:
        event.clientY >= pane.height - 300 ? pane.height - event.clientY + pane.top : undefined,
    };
  };

  // Persist the user's viewport (position + zoom) to localStorage for the current flow
  // version whenever they pan/zoom, so it can be restored on refresh and parent/sub-flow
  // navigation instead of re-centering the canvas each time.
  useOnViewportChange({
    onChange: (viewport) => {
      setViewportState(viewport);
      saveViewport(currentFlow.versionId, viewport);
    },
  });

  const onNodeContextMenu = useCallback(
    (event: React.MouseEvent, node: Node) => {
      event.preventDefault();
      const position = calculateMenuPosition(event);
      if (!position) return;

      setSelectedNode(node);
      setSelectedEdge(null);
      setMenu(position);

      if (import.meta.env.MODE !== "production") console.log("NODE:", node);
    },
    [setSelectedNode, setSelectedEdge, setMenu],
  );

  // Define onEdgeContextMenu handler
  const onEdgeContextMenu = useCallback(
    (event: React.MouseEvent, edge: Edge) => {
      event.preventDefault();
      const position = calculateMenuPosition(event);
      if (!position) return;

      setSelectedEdge(edge);
      setSelectedNode(null);
      setMenu(position);

      if (import.meta.env.MODE !== "production") console.log("EDGE:", edge);
    },
    [setSelectedNode, setSelectedEdge, setMenu],
  );

  const onPaneContextMenu = useCallback(
    (event: MouseEvent | React.MouseEvent<Element, MouseEvent>) => {
      event.preventDefault();
      const position = calculateMenuPosition(event);
      if (!position) return;

      setSelectedNode(null);
      setSelectedEdge(null);
      setMenu(position);
    },
    [setSelectedNode, setSelectedEdge, setMenu],
  );

  const onPaneClick = useCallback(() => {
    setMenu(null);
  }, [setMenu]);

  const { setSelectedNodes, setMultipleNodesSelected } = useTrackSelectionStore(
    useShallow((state) => ({
      setSelectedNodes: state.setSelectedNodes,
      setMultipleNodesSelected: state.setMultipleNodesSelected,
    })),
  );

  const handleSelectionChange = useCallback(
    ({ nodes }: OnSelectionChangeParams) => {
      setSelectedNode(nodes[0] || null);
      setSelectedNodes(nodes);
      setMultipleNodesSelected(nodes.length > 1);

      // Collaboration locking: acquire a lock on the newly selected node and release
      // the previously locked node (or when the selection is cleared) so locks don't
      // leak when the user closes the config panel / deselects.
      const primaryId = nodes[0]?.id;
      const prevLockedId = lockedNodeIdRef.current;

      if (primaryId && primaryId !== prevLockedId) {
        if (prevLockedId) {
          releaseLock(`${currentFlow.versionId}:${LockTargetType.Node}:${prevLockedId}`);
        }
        void acquireLock(LockTargetType.Node, primaryId);
        lockedNodeIdRef.current = primaryId;
      } else if (!primaryId && prevLockedId) {
        releaseLock(`${currentFlow.versionId}:${LockTargetType.Node}:${prevLockedId}`);
        lockedNodeIdRef.current = null;
      }
    },
    [
      setSelectedNode,
      setSelectedNodes,
      setMultipleNodesSelected,
      acquireLock,
      releaseLock,
      currentFlow.versionId,
    ],
  );

  // Render ReactFlow component
  return (
    <ResizablePanelGroup orientation="horizontal" className="!bg-bg p-1.5">
      <ResizablePanel
        defaultSize="60%"
        minSize="35%"
        className="overflow-hidden rounded-xl bg-surface"
      >
        <div ref={reactFlowWrapper} className="relative h-full w-full">
          <FlowBreadcrumbs />
          <ReactFlow
            colorMode={isDark ? "dark" : "light"}
            fitView
            minZoom={0.1}
            panOnDrag={panOnDrag}
            panOnScroll
            defaultEdgeOptions={defaultEdgeOptions}
            nodeTypes={customNodeTypeObjMemo}
            edgeTypes={customEdgesTypeObjMemo}
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onNodesDelete={handleNodesDelete}
            onSelectionChange={handleSelectionChange}
            onEdgesChange={onEdgesChange}
            onBeforeDelete={() => onBeforeDelete({ nodes, edges })}
            onConnect={onConnect}
            deleteKeyCode={"Delete"}
            onNodeContextMenu={onNodeContextMenu}
            onEdgeContextMenu={onEdgeContextMenu}
            onPaneContextMenu={onPaneContextMenu}
            onPaneClick={onPaneClick}
            onPaneMouseMove={onPaneMouseMove}
            // onlyRenderVisibleElements
            snapToGrid={true}
            snapGrid={[16, 16]}
          >
            <AutoFollowExecutingNode />
            <ViewControls />
            <ClearRunResultsPanel />
            <BackgroundExt />
            <MiniMapExt />
            <RemoteCursors />
          </ReactFlow>
          <ReactFlowContextMenu />
          <CanvasNodeDetailPanel />
          {/* Non-modal node config drawer — canvas-level mount next to the other
            fixed panels so it shares their stacking context. */}
          <DCPDialog closeWhenNodeRemoved />
          <div className="pointer-events-none absolute left-1/2 top-3 z-20 flex -translate-x-1/2 flex-col items-center gap-2">
            <FlowActionLockBanner />
            <ViewOnlyBanner />
          </div>
          {isLoading && (
            <div className="absolute inset-0 -top-16 flex items-center justify-center  backdrop-blur-sm">
              <LoadingSpinner className="h-6 w-6 text-primary" />
            </div>
          )}
        </div>

        <ReactFlowDialogWrapper />
        <SearchCommandDialog />
      </ResizablePanel>
    </ResizablePanelGroup>
  );
};

/** Lazy Automation canvas entry: owns the provider so Chat and Voice never mount the canvas tree. */
export const FlowCanvas = (props: FlowCanvasProps) => (
  <ReactFlowProvider>
    <FlowCanvasContent {...props} />
  </ReactFlowProvider>
);
