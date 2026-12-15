import { VoiceCallView } from "@avplatform/assistant-chat";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import { PhoneIcon } from "@phosphor-icons/react";
import { useEffect, useLayoutEffect, useState } from "react";

import { DetailPaneHeader } from "@/components/panel/components/DetailPaneHeader";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import { VOICE_ENGINE_LABELS } from "../constants/voice-builder.constant";
import { useVoicePendingChecks } from "../hooks/useVoicePendingChecks.hook";
import { useVoiceTestCall } from "../hooks/useVoiceTestCall.hook";
import { useVoiceBuilderStore } from "../stores/voice-builder.store";
import type { VoiceEngineMode } from "../types/voice-builder.type";
import { formatPendingSections } from "../utils/voice-builder.util";
import { VoiceTestCallHeader } from "./VoiceTestCallHeader";

/** Studio test call: runs a real session against the draft agent. */
export const VoiceTestConsole = ({
  engineMode,
  modelLabel,
  onCallActiveChange,
}: {
  engineMode?: VoiceEngineMode;
  modelLabel?: string;
  /** Called with `true` when a call starts and `false` when it ends, so the page can make room. */
  onCallActiveChange?: (isActive: boolean) => void;
}) => {
  const agentName = useCurrentFlowStore((state) => state.currentFlow.name) || "Agent";
  const isPublished = useCurrentFlowStore((state) => state.currentFlow.isPublished);
  const pendingChecks = useVoicePendingChecks();
  const configRevision = useVoiceBuilderStore((state) => state.configRevision);
  const setActiveSection = useVoiceBuilderStore((state) => state.setActiveSection);
  const [errorRevision, setErrorRevision] = useState<number | null>(null);

  const call = useVoiceTestCall();

  useEffect(() => {
    setErrorRevision(call.error ? useVoiceBuilderStore.getState().configRevision : null);
  }, [call.error]);

  useLayoutEffect(() => {
    if (!call.isActive || !onCallActiveChange) return;
    onCallActiveChange(true);
    return () => onCallActiveChange(false);
  }, [call.isActive, onCallActiveChange]);

  const isErrorStale =
    call.state === "error" && errorRevision !== null && configRevision !== errorRevision;
  const shownCall = isErrorStale ? { ...call, state: "idle" as const, error: null } : call;
  const isIncomplete = !isPublished && pendingChecks.length > 0;
  const subtitle = [
    isPublished ? "Published version" : "Draft version",
    engineMode && VOICE_ENGINE_LABELS[engineMode],
    modelLabel,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <>
      {call.isActive && (
        <div aria-hidden="true" className="fixed inset-0 z-40 bg-scrim backdrop-blur-sm" />
      )}
      <VoiceCallView
        call={shownCall}
        agentName={agentName}
        variant={call.isActive ? "stage" : "panel"}
        className={cn(
          call.isActive &&
            "fixed inset-2 z-50 h-auto overflow-hidden rounded-2xl bg-surface shadow-pop ring-1 ring-line sm:inset-4",
        )}
        showDiagnostics
        startDisabled={isPublished || isIncomplete || call.isSavingDraft}
        statusLabel={call.isSavingDraft ? "Saving draft…" : undefined}
        idleTitle={isIncomplete ? "Finish setup to test" : "Call your agent"}
        idleDescription={
          isPublished
            ? "Published versions can no longer be tested. Open a draft version to run a test call."
            : isIncomplete
              ? `Complete ${formatPendingSections(pendingChecks)} before starting a call. ${pendingChecks[0].hint}`
              : "A live call with your draft agent. Tools run for real and the transcript is saved."
        }
        idleAction={
          isIncomplete ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setActiveSection(pendingChecks[0].section)}
            >
              Go to {pendingChecks[0].label}
            </Button>
          ) : undefined
        }
        header={
          call.isActive ? (
            <VoiceTestCallHeader
              agentName={agentName}
              isDraft={!isPublished}
              engineLabel={engineMode && VOICE_ENGINE_LABELS[engineMode]}
              modelLabel={modelLabel}
            />
          ) : (
            <DetailPaneHeader
              Icon={PhoneIcon}
              eyebrow={subtitle}
              title="Test call"
              aside={!isPublished && <Badge variant="draft">Draft</Badge>}
              className="px-4"
            />
          )
        }
      />
    </>
  );
};
