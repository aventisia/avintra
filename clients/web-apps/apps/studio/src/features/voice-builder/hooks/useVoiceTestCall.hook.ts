import { useLiveVoiceCall } from "@avplatform/assistant-chat";
import { useState } from "react";

import { useDynamicConfigPanelStore } from "@/features/dynamic-config-panel";
import { isCanvasDirty, useSaveFlow } from "@/features/react-flow/hooks/useSaveFlow";
import { useCurrentFlowStore } from "@/stores/current-flow-store";
import { useReactFlowExtStore } from "@/stores/react-flow-ext-store";

import { createVoiceSession, endVoiceSession } from "../apis/voice-session.apis";

const unsavedDraftReason = () =>
  useCurrentFlowStore.getState().currentFlow?.accessType === "View"
    ? "You have view-only access, so your changes can't be saved for a test call."
    : "Published versions can't be changed. Open a draft to test your changes.";

/** Studio test call: saves pending settings when the draft changed, then starts a real session. */
export const useVoiceTestCall = () => {
  const { saveData } = useSaveFlow();
  const [isSavingDraft, setIsSavingDraft] = useState(false);

  const call = useLiveVoiceCall({
    flowVersionId: useCurrentFlowStore((state) => state.currentFlow.versionId),
    mode: "test",
    measureLatency: true,
    prepare: async () => {
      await useDynamicConfigPanelStore.getState().flushForm?.();

      const { isSavePending, savedSnapshot, nodes, edges, flowVariablesObject } =
        useReactFlowExtStore.getState();
      const draftChanged = isCanvasDirty(savedSnapshot, isSavePending, {
        nodes,
        edges,
        flowVariablesObject: flowVariablesObject ?? [],
      });
      if (!draftChanged) return;

      setIsSavingDraft(true);
      try {
        if (!(await saveData())) throw new Error(unsavedDraftReason());
      } finally {
        setIsSavingDraft(false);
      }
    },
    createSession: async (request, signal) => {
      const response = await createVoiceSession(
        {
          ...request,
          flowVersionId: useCurrentFlowStore.getState().currentFlow.versionId,
          mode: "test",
        },
        signal,
      );

      if (!response.data)
        throw new Error(response.message || "Voice session could not be started.");
      return response.data;
    },
    endSession: endVoiceSession,
  });

  return { ...call, isSavingDraft };
};
