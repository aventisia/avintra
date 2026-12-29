import { type ThreadMessageLike } from "@assistant-ui/react";
import {
  ChatSession,
  ChatWelcome,
  modelDisplayName,
  toSuggestedActionStarters,
} from "@avplatform/chat";
import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import { ModelPicker } from "@avplatform/ui/model-picker";
import { Tooltip } from "@avplatform/ui/tooltip";
import { PlusIcon } from "@phosphor-icons/react";
import { useCallback, useMemo, useState } from "react";

import { useDynamicConfigPanelStore } from "@/features/dynamic-config-panel";
import { isCanvasDirty, useSaveFlow } from "@/features/react-flow/hooks/useSaveFlow";
import { useCurrentFlowStore } from "@/stores/current-flow-store";
import { useReactFlowExtStore } from "@/stores/react-flow-ext-store";
import { getProviderBrandIcon } from "@/utils/provider-brand-icons.util";
import { BUNDLED_ICON_DARK_BG_CLASS } from "@/utils/resolve-asset-src.util";

import { studioChatSessionHost } from "../utils/studio-chat-session-host.util";
import { transcribeSpeechRecording } from "../utils/transcribe-speech-recording.util";
import { useChatAgentVoiceConfig } from "../voice/hooks/useChatAgentVoiceConfig.hook";

const unsavedDraftReason = () =>
  useCurrentFlowStore.getState().currentFlow?.accessType === "View"
    ? "You have view-only access, so your changes can't be saved for a test chat."
    : "Published versions can't be changed. Open a draft to test your changes.";

type StudioTestChatProps = {
  flowVersionId: string;
  model?: { provider?: string; model: string };
  defaultActions: readonly string[];
  initialMessages: readonly ThreadMessageLike[];
  isLocked: boolean;
  lockedMessage: string;
  onRequestComplete: () => void;
};

/** The Studio agent test panel: the shared chat on the draft version in temporary mode. */
export const StudioTestChat = ({
  flowVersionId,
  model,
  defaultActions,
  initialMessages,
  isLocked,
  lockedMessage,
  onRequestComplete,
}: StudioTestChatProps) => {
  const [sessionKey, setSessionKey] = useState(0);
  const currentFlow = useCurrentFlowStore((state) => state.currentFlow);
  const { stt, voice } = useChatAgentVoiceConfig();
  const { saveData } = useSaveFlow();
  const refId = currentFlow?.id ?? "";
  const refName = currentFlow?.name ?? "";

  const transcribe = useMemo(
    () =>
      stt?.model
        ? (audio: Blob) =>
            transcribeSpeechRecording(audio, { stt, refId, refName, language: voice?.language })
        : undefined,
    [stt, refId, refName, voice?.language],
  );

  const events = useMemo(() => ({ onRequestComplete }), [onRequestComplete]);

  const modelGroups = useMemo(
    () =>
      model
        ? [
            {
              label: model.provider ?? "",
              icon: getProviderBrandIcon(model.provider),
              models: [{ key: model.model, label: modelDisplayName(model.model) }],
            },
          ]
        : [],
    [model],
  );
  const startNewSession = useCallback(() => setSessionKey((key) => key + 1), []);

  const prepareTestSession = useCallback(async () => {
    await useDynamicConfigPanelStore.getState().flushForm?.();

    const { isSavePending, savedSnapshot, nodes, edges, flowVariablesObject } =
      useReactFlowExtStore.getState();
    const draftChanged = isCanvasDirty(savedSnapshot, isSavePending, {
      nodes,
      edges,
      flowVariablesObject: flowVariablesObject ?? [],
    });
    if (!draftChanged) return;

    if (!(await saveData())) throw new Error(unsavedDraftReason());
  }, [saveData]);

  return (
    <div className="relative flex h-full flex-col bg-background">
      <div className="absolute right-1 top-1 z-10">
        <Tooltip content="New session" side="bottom">
          <Button
            type="button"
            variant="ghost"
            size="icon8"
            aria-label="New session"
            onClick={startNewSession}
          >
            <PlusIcon className="size-4" />
          </Button>
        </Tooltip>
      </div>
      <div className="min-h-0 flex-1">
        {isLocked ? (
          <div className="m-4 rounded-lg border bg-muted px-4 py-3 text-center text-sm text-muted-foreground">
            {lockedMessage}
          </div>
        ) : (
          <ChatSession
            key={`${flowVersionId}-${sessionKey}`}
            host={studioChatSessionHost}
            flowVersionId={flowVersionId}
            isTemporary
            prepare={prepareTestSession}
            hasArtifactViewer
            initialMessages={initialMessages}
            events={events}
            thread={{
              placeholder: "Message your agent…",
              welcome: (
                <ChatWelcome
                  title="Test your agent"
                  description="Try it before you publish. Test history is not saved."
                />
              ),
              starters: toSuggestedActionStarters(defaultActions),
              transcribe,
              composerTools: (
                <div className="flex min-w-0 items-center gap-0.5">
                  {model && (
                    <ModelPicker
                      groups={modelGroups}
                      value={model.model}
                      onChange={() => {}}
                      allowAuto={false}
                      disabled
                      renderIcon={(icon, className) => (
                        <img
                          src={`${import.meta.env.BASE_URL}${icon.replace(/^\//, "")}`}
                          alt=""
                          className={cn(className, BUNDLED_ICON_DARK_BG_CLASS, "dark:p-px")}
                        />
                      )}
                    />
                  )}
                </div>
              ),
            }}
          />
        )}
      </div>
    </div>
  );
};
