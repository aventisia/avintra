import { FieldHelpPopover } from "@avplatform/ui/form";
import { ArrowsLeftRightIcon, WaveformIcon } from "@phosphor-icons/react";
import { useController, useFormContext } from "react-hook-form";

import { ConfigFieldCount, ResourceList } from "@/features/dynamic-config-panel";

import { VOICE_FIELDS } from "../constants/voice-builder.constant";
import { useManagerAgentOptions } from "../hooks/useManagerAgentOptions.hook";
import { MAX_MANAGER_TARGETS, normalizeManagerTargets } from "../utils/voice-handover.util";
import { VoiceBuilderSection } from "./VoiceBuilderSection";
import { VoiceEscalationStage } from "./VoiceEscalationStage";
import { VoiceStage } from "./VoiceStage";
import { VoiceTabHeading } from "./VoiceTabHeading";

/** Handover tab: the agents and the people this agent can pass a call to, on one rail. */
export const VoiceHandoverSection = () => (
  <VoiceBuilderSection
    id="handover"
    intro={
      <div className="space-y-1">
        <VoiceTabHeading label="Handover" title="Who takes over when the agent cannot help" />
        <p className="text-hint text-muted-foreground">
          Both optional. Without them, the agent stays on the call.
        </p>
      </div>
    }
  >
    <ol aria-label="Handover settings" className="pt-1">
      <Agent2AgentStage />
      <VoiceEscalationStage />
    </ol>
  </VoiceBuilderSection>
);

const Agent2AgentStage = () => {
  const { formState } = useFormContext();
  const readOnly = formState.disabled;
  const { field } = useController({ name: VOICE_FIELDS.managerAgents });
  const { field: legacyField } = useController({ name: VOICE_FIELDS.managerAgent });
  const targets = normalizeManagerTargets(field.value, legacyField.value);
  const { options, isLoading, isError } = useManagerAgentOptions();

  // IMPORTANT NOTE: the legacy key is updated with the array so clearing the last
  // agent cannot re-read the old value on the next save.
  const updateTargets = (next: string[]) => {
    if (readOnly) return;
    field.onChange(next);
    legacyField.onChange(next[0] ?? "");
  };

  return (
    <VoiceStage
      Icon={ArrowsLeftRightIcon}
      tone="sky"
      role="Delegates"
      title="Agent2Agent handover"
      description="Pass the call to another Voice agent."
      hasNext
      mark={targets.length > 0 ? "ready" : "idle"}
      aside={
        <span className="flex shrink-0 items-center gap-1.5">
          <FieldHelpPopover content="Each agent answers with its own persona, tools, knowledge, and voice, and can pass the call on or hand it back. One without its own engine, model, or voice uses this agent's." />
          <ConfigFieldCount
            count={targets.length}
            noun="agents"
            max={MAX_MANAGER_TARGETS}
            ariaLabel={`${targets.length} of ${MAX_MANAGER_TARGETS} agents attached`}
          />
        </span>
      }
    >
      <ResourceList
        selected={targets}
        onChange={updateTargets}
        options={options}
        isLoading={isLoading}
        isError={isError}
        max={MAX_MANAGER_TARGETS}
        Icon={WaveformIcon}
        tone="sky"
        noun={["agent", "agents"]}
        emptyHint="No agents attached yet."
        disabled={readOnly}
      />
      {isError && (
        <p role="alert" className="text-hint text-bad">
          Agent names could not be loaded. Try again later.
        </p>
      )}
    </VoiceStage>
  );
};
