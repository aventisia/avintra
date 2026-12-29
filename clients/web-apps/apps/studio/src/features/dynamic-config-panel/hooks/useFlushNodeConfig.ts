import { toast } from "@avplatform/ui/sonner";
import { FieldValues, UseFormReturn } from "react-hook-form";

import { NodeInputType, NodeOutputType } from "@/types/node-data-type";

import { useDynamicConfigPanelStore } from "../stores/dcp-store";
import { refineSubmittedIO } from "../utils/refine-submitted-io";
import { isSameSelectedAgent } from "../utils/selected-agent-identity.util";
import { useUpdateNodeDataIO } from "./useUpdateNodeDataIO";

/**
 * Imperative commit registered in the DCP store by the active config form.
 * Async because committing composite fields may be async. Returns void.
 */
export type FlushFormFn = () => void | Promise<void>;

type FlushExtras = {
  selectAgent?: { [key: string]: string } | null;
  selectModel?: { [key: string]: string } | null;
};

type UseFlushNodeConfigArgs = {
  form: UseFormReturn<FieldValues>;
  nodeId?: string;
  nodeUniqueName: string;
  inputKeys: string[];
  outputKeys: string[];
  nodeLabel?: string;
  isLabelDirty: boolean;
  extras?: FlushExtras;
  /** Runs before the dirty check; returning true forces the commit through. */
  beforeFlush?: (form: UseFormReturn<FieldValues>) => boolean | void;
  /** Read-only history views never commit edits. */
  readOnly?: boolean;
};

/** Stable stringify with sorted object keys so key order never affects equality. */
export const stableStringify = (value: unknown): string => {
  if (value === null || typeof value !== "object") return JSON.stringify(value) ?? "";
  if (Array.isArray(value)) return `[${value.map((v) => stableStringify(v)).join(",")}]`;
  const entries = Object.entries(value as Record<string, unknown>)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([k, v]) => `${JSON.stringify(k)}:${stableStringify(v)}`);
  return `{${entries.join(",")}}`;
};

/**
 * Shared commit for all node-config forms (DCP / CallAgent).
 *
 * Reads priors from the DCP store at flush time so boundary handlers never
 * use a stale closure. Values are persisted as-is regardless of validation:
 * incomplete/invalid configs are intentional mid-edit state the user expects
 * to keep after closing the panel and complete later. No validation blocks the
 * commit and no error/revert toasts are shown at any boundary; existing field
 * errors stay visible until the value is fixed.
 *
 * IMPORTANT NOTE: selector extras (selectAgent/selectModel) are
 * part of the change check — comparing inputs/outputs alone silently drops
 * selector-only changes.
 */
export const useFlushNodeConfig = ({
  form,
  nodeId,
  nodeUniqueName,
  inputKeys,
  outputKeys,
  nodeLabel,
  isLabelDirty,
  extras,
  beforeFlush,
  readOnly = false,
}: UseFlushNodeConfigArgs) => {
  const { updateNodeDataIO, updateFlowVariablesObject } = useUpdateNodeDataIO();

  const flushNow = async (options?: { force?: boolean }): Promise<void> => {
    if (readOnly) return;
    const preDirtied = beforeFlush?.(form) ?? false;
    // Commit in-progress composite field edits (e.g. an unfinished tool) first;
    // these may not flip formState.isDirty on their own.
    const pendingFieldCommitted =
      useDynamicConfigPanelStore.getState().flushPendingFieldEdits?.() ?? false;

    // Read priors fresh so a flush in the same tick as a store update is correct
    const prior = useDynamicConfigPanelStore.getState().nodeData;

    const selectAgent = extras?.selectAgent;
    const selectModel = extras?.selectModel ?? undefined;
    const selectAgentChanged =
      selectAgent !== undefined && !isSameSelectedAgent(selectAgent, prior?.selectedAgent);
    const selectModelChanged =
      selectModel !== undefined &&
      stableStringify(selectModel ?? null) !== stableStringify(prior?.selectedModel ?? null);
    const selectorChanged = selectAgentChanged || selectModelChanged;

    if (
      !preDirtied &&
      !options?.force &&
      !form.formState.isDirty &&
      !pendingFieldCommitted &&
      !isLabelDirty &&
      !selectorChanged
    ) {
      return;
    }

    const formData = form.getValues() as Record<string, unknown>;

    // Extract node inputs and outputs from formData
    const { inputs, outputs: rawOutputs } = refineSubmittedIO(
      nodeUniqueName,
      formData,
      inputKeys,
      outputKeys,
    );

    const outputs: NodeOutputType[] = rawOutputs;

    if (!nodeId) {
      toast.error("Node id is undefined. Cannot update node data");
      console.error("Node id is undefined. Cannot update node data.");
      return;
    }

    const priorInputs: NodeInputType[] = prior?.inputs ?? [];
    const priorOutputs: NodeOutputType[] = prior?.outputs ?? [];

    const isChanged =
      isLabelDirty ||
      selectorChanged ||
      stableStringify(inputs) !== stableStringify(priorInputs) ||
      stableStringify(outputs) !== stableStringify(priorOutputs);

    if (isChanged) {
      updateNodeDataIO(nodeId, inputs, outputs, nodeLabel, selectAgent, selectModel);

      // Update flow variables object from real outputs or from SetVariableNode's dynamic variable name
      const variableName = formData["VariableName"]?.toString();
      if (nodeUniqueName === "SetVariableNode" && variableName) {
        updateFlowVariablesObject(nodeId, [
          {
            key: variableName,
            value: { value: variableName, enabled: true },
          },
        ]);
      } else if (outputs.length > 0) {
        updateFlowVariablesObject(nodeId, outputs);
      }
    }

    // Re-baseline the form so a subsequent boundary does not re-commit changes
    // that were just committed
    form.reset(form.getValues(), { keepErrors: true });
  };

  return { flushNow };
};
