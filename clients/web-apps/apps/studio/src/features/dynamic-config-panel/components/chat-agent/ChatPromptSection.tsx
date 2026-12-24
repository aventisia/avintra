import { BracketsCurlyIcon, IdentificationCardIcon, ListChecksIcon } from "@phosphor-icons/react";
import { useFormContext, useWatch } from "react-hook-form";

import { useIsVersionHistoryRoute } from "@/features/version-history/hooks/useIsVersionHistoryRoute";
import { VoiceBuilderSection } from "@/features/voice-builder/components/VoiceBuilderSection";
import { VoiceStage } from "@/features/voice-builder/components/VoiceStage";
import { VoiceStageVariables } from "@/features/voice-builder/components/VoiceStageVariables";
import { VoiceTabHeading } from "@/features/voice-builder/components/VoiceTabHeading";
import { VoiceVariablesEditor } from "@/features/voice-builder/components/VoiceVariablesEditor";
import type { VoiceStageMark } from "@/features/voice-builder/types/voice-builder.type";
import { findPlaceholders } from "@/features/voice-builder/utils/voice-builder.util";

import { CHAT_AGENT_FIELDS } from "../../constants/chat-agent-fields.constant";
import { ConfigPanelAutosizeTextareaField } from "../fields-for-form/ConfigPanelAutosizeTextareaField";
import { PersonaPromptAction } from "../fields-for-form/prompt-field/PersonaPromptAction";

const PERSONA_FIELDS = {
  goal: CHAT_AGENT_FIELDS.goal,
  role: CHAT_AGENT_FIELDS.role,
  instructions: CHAT_AGENT_FIELDS.instructions,
};

const WATCHED_FIELDS = [
  CHAT_AGENT_FIELDS.role,
  CHAT_AGENT_FIELDS.goal,
  CHAT_AGENT_FIELDS.instructions,
  CHAT_AGENT_FIELDS.variables,
];

const hasText = (value: unknown) => typeof value === "string" && value.trim().length > 0;

const toVariableMap = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};

const PromptField = ({
  name,
  label,
  description,
  maxHeight,
}: {
  name: string;
  label: string;
  description: string;
  maxHeight?: number;
}) => (
  <ConfigPanelAutosizeTextareaField
    name={name}
    label={label}
    description={description}
    minHeight={0}
    maxHeight={maxHeight}
    hideVariablesTrigger
  />
);

/** Prompt tab: persona, instructions, and the dynamic variables that fill their placeholders. */
export const ChatPromptSection = ({ tab }: { tab: string }) => {
  const isAgentHistory = useIsVersionHistoryRoute();
  const { formState } = useFormContext();
  const [role, goal, instructions, variables] = useWatch({ name: WATCHED_FIELDS });

  const personaVariables = findPlaceholders([role, goal]);
  const instructionVariables = findPlaceholders([instructions]);
  const usedVariables = findPlaceholders([role, goal, instructions]);
  const variableMap = toVariableMap(variables);
  const definedVariables = Object.keys(variableMap);
  const missingVariables = usedVariables.filter((name) => !Object.hasOwn(variableMap, name));
  const hasUnfilledVariable = usedVariables.some((name) => !hasText(variableMap[name]));

  const variablesMark: VoiceStageMark = hasUnfilledVariable
    ? "todo"
    : definedVariables.length > 0
      ? "ready"
      : "idle";

  return (
    <VoiceBuilderSection
      id={tab}
      action={
        isAgentHistory ? undefined : (
          <PersonaPromptAction
            fields={PERSONA_FIELDS}
            promptTarget="ChatAgentPersona"
            disabled={formState.disabled}
          />
        )
      }
      intro={<VoiceTabHeading label="Prompt" title="Who the agent is and how it replies" />}
    >
      <ol aria-label="Prompt stages" className="pt-1">
        <VoiceStage
          Icon={IdentificationCardIcon}
          tone="primary"
          role="Is"
          title="Persona"
          description="Who the agent is and what it must achieve."
          hasNext
          mark={hasText(role) || hasText(goal) ? "ready" : "idle"}
        >
          <PromptField
            name={CHAT_AGENT_FIELDS.role}
            label="Role"
            description="Who the agent is and how it presents itself."
          />
          <PromptField
            name={CHAT_AGENT_FIELDS.goal}
            label="Goal"
            description="What the agent should achieve in the conversation."
          />
          <VoiceStageVariables
            names={personaVariables}
            emptyHint="No variables in the persona yet."
          />
        </VoiceStage>

        <VoiceStage
          Icon={ListChecksIcon}
          tone="teal"
          role="Follows"
          title="Instructions"
          description="Rules the agent keeps to in every reply."
          hasNext
          mark={hasText(instructions) ? "ready" : "idle"}
        >
          <PromptField
            name={CHAT_AGENT_FIELDS.instructions}
            label="Instructions"
            description="Rules and guidance the agent follows in every reply."
            maxHeight={400}
          />
          <VoiceStageVariables
            names={instructionVariables}
            emptyHint="No variables in the instructions yet."
          />
        </VoiceStage>

        <VoiceStage
          Icon={BracketsCurlyIcon}
          tone="sky"
          role="Fills"
          title="Dynamic variables"
          description="Values that fill {{name}} placeholders in every chat."
          mark={variablesMark}
        >
          <VoiceVariablesEditor
            name={CHAT_AGENT_FIELDS.variables}
            sourceLabel="persona or instructions"
            usedNames={usedVariables}
            missingNames={missingVariables}
          />
        </VoiceStage>
      </ol>
    </VoiceBuilderSection>
  );
};
