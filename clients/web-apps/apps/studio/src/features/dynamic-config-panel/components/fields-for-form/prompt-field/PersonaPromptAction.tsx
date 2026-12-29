import { toast } from "@avplatform/ui/sonner";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { isCommunityDeployment } from "@avplatform/ui/utils";
import { useEffect } from "react";
import { useFormContext } from "react-hook-form";
import { useShallow } from "zustand/react/shallow";

import { useIsVersionHistoryRoute } from "@/features/version-history/hooks/useIsVersionHistoryRoute";
import { useCurrentFlowStore } from "@/stores/current-flow-store";

import type { PersonaPromptTarget } from "../../../dtos/persona-prompt-dto";
import { usePersonaPromptMutation } from "../../../hooks/usePersonaPromptMutation";
import {
  VOICE_AGENT_GOAL_FIELD,
  VOICE_AGENT_INSTRUCTIONS_FIELD,
  VOICE_AGENT_ROLE_FIELD,
  joinVoiceAgentPromptSections,
  splitVoiceAgentPromptSections,
} from "../../../utils/voice-agent-prompt-sections.util";
import { PromptActionButton } from "../../dcp-tabs/PromptActionButton";
import { CommunityPromptUpgradeButton } from "./CommunityPromptUpgradeButton";

type PersonaFieldNames = { goal: string; role: string; instructions: string };

const VOICE_PERSONA_FIELDS: PersonaFieldNames = {
  goal: VOICE_AGENT_GOAL_FIELD,
  role: VOICE_AGENT_ROLE_FIELD,
  instructions: VOICE_AGENT_INSTRUCTIONS_FIELD,
};

type PersonaPromptActionProps = {
  /** Disables the action (e.g. read-only panel). */
  disabled?: boolean;
  /** Form fields of the persona; defaults to the voice agent's. */
  fields?: PersonaFieldNames;
  /** Generation template; defaults to the voice agent's. */
  promptTarget?: PersonaPromptTarget;
};

/**
 * Single contextual action for an agent persona: generates a sample
 * Goal/Role/Instructions block when all fields are empty, otherwise refines them.
 */
const PersonaPromptAction = ({
  disabled,
  fields = VOICE_PERSONA_FIELDS,
  promptTarget = "VoiceAgentSystemPrompt",
}: PersonaPromptActionProps) => {
  const { setValue, watch } = useFormContext();

  const { currentFlow } = useCurrentFlowStore(
    useShallow((state) => ({
      currentFlow: state.currentFlow,
    })),
  );

  const { mutate, data, isPending } = usePersonaPromptMutation();
  const isAgentHistory = useIsVersionHistoryRoute();
  const { userSession } = useUserSessionStore(
    useShallow((state) => ({
      userSession: state.userSession,
    })),
  );
  const isCommunity = isCommunityDeployment(userSession);

  const goal = (watch(fields.goal) as string | undefined) ?? "";
  const role = (watch(fields.role) as string | undefined) ?? "";
  const instructions = (watch(fields.instructions) as string | undefined) ?? "";
  const isImprove = [goal, role, instructions].some((value) => value.trim().length > 0);

  useEffect(() => {
    if (disabled || isAgentHistory) return;
    if (typeof data?.data !== "string" || data.data.trim().length === 0) return;

    const sections = splitVoiceAgentPromptSections(data.data);

    if (!sections) {
      toast.warning("Could not read the generated sections. The fields were left unchanged.");
      return;
    }

    setValue(fields.goal, sections.goal, { shouldDirty: true });
    setValue(fields.role, sections.role, { shouldDirty: true });
    setValue(fields.instructions, sections.instructions, { shouldDirty: true });
  }, [disabled, isAgentHistory, data, fields, setValue]);

  const handleClick = () => {
    if (disabled || isPending || isAgentHistory) return;

    mutate({
      refType: "Agent",
      promptTarget,
      refId: currentFlow.versionId,
      refName: currentFlow.name,
      payload: joinVoiceAgentPromptSections({ goal, role, instructions }),
    });
  };

  if (isAgentHistory) return null;

  if (isCommunity) {
    return disabled ? null : (
      <CommunityPromptUpgradeButton label={isImprove ? "Improve with AI" : "Generate"} />
    );
  }

  return (
    <PromptActionButton
      label={isImprove ? "Improve with AI" : "Generate"}
      loadingLabel="Generating…"
      isPending={isPending}
      disabled={disabled}
      onClick={handleClick}
    />
  );
};

export { PersonaPromptAction };
