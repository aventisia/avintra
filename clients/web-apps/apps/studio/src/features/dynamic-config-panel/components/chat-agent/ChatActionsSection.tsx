import { Switch } from "@avplatform/ui";
import { AutosizeTextareaField } from "@avplatform/ui/form";
import { ChatsCircleIcon, LightbulbIcon } from "@phosphor-icons/react";
import { useController, useFormContext, useWatch } from "react-hook-form";

import { VoiceBuilderSection } from "@/features/voice-builder/components/VoiceBuilderSection";
import { VoiceStage } from "@/features/voice-builder/components/VoiceStage";
import { VoiceTabHeading } from "@/features/voice-builder/components/VoiceTabHeading";

import { CHAT_AGENT_FIELDS } from "../../constants/chat-agent-fields.constant";
import { DefaultActionsField } from "./DefaultActionsField";

const DEFAULT_ACTIONS_FIELD = `${CHAT_AGENT_FIELDS.recommendedActions}.defaultActions`;
const FOLLOW_UPS_ENABLED_FIELD = `${CHAT_AGENT_FIELDS.recommendedActions}.enableDynamicActions`;
const FOLLOW_UPS_PROMPT_FIELD = `${CHAT_AGENT_FIELDS.recommendedActions}.followUpMessagePrompt`;

/** Other tab: the actions offered when a chat starts and the follow-ups offered during it. */
export const ChatActionsSection = ({ tab }: { tab: string }) => {
  const { formState } = useFormContext();
  const readOnly = formState.disabled;
  const defaultActions = useWatch({ name: DEFAULT_ACTIONS_FIELD });
  const { field: followUps } = useController({ name: FOLLOW_UPS_ENABLED_FIELD });
  const hasDefaultActions = Array.isArray(defaultActions) && defaultActions.length > 0;
  const followUpsEnabled = followUps.value === true;

  return (
    <VoiceBuilderSection
      id={tab}
      intro={
        <div className="space-y-1">
          <VoiceTabHeading label="Other" title="What the agent suggests during a chat" />
          <p className="text-hint text-muted-foreground">
            All optional. Suggestions are messages the user can send with one click.
          </p>
        </div>
      }
    >
      <ol aria-label="Suggestions" className="pt-1">
        <VoiceStage
          Icon={LightbulbIcon}
          tone="sky"
          role="Offers"
          title="Default actions"
          description="Suggestions shown before the first message."
          hasNext
          mark={hasDefaultActions ? "ready" : "idle"}
        >
          <DefaultActionsField name={DEFAULT_ACTIONS_FIELD} />
        </VoiceStage>
        <VoiceStage
          Icon={ChatsCircleIcon}
          tone="teal"
          role="Continues"
          title="Follow-up messages"
          description="Suggestions the agent writes after each reply."
          mark={followUpsEnabled ? "ready" : "idle"}
          aside={
            <Switch
              size="sm"
              checked={followUpsEnabled}
              onCheckedChange={(checked) => {
                if (readOnly) return;
                followUps.onChange(checked);
              }}
              disabled={readOnly}
              aria-label="Generate follow-up messages"
            />
          }
        >
          {followUpsEnabled && (
            <AutosizeTextareaField
              name={FOLLOW_UPS_PROMPT_FIELD}
              label="Follow-up messages prompt"
              minHeight={0}
              size="sm"
              disabled={readOnly}
            />
          )}
        </VoiceStage>
      </ol>
    </VoiceBuilderSection>
  );
};
