import { VoiceBuilderSection } from "@/features/voice-builder/components/VoiceBuilderSection";
import { ContextStages } from "@/features/voice-builder/components/VoiceContextSection";
import { VoiceTabHeading } from "@/features/voice-builder/components/VoiceTabHeading";

import { CHAT_AGENT_FIELDS } from "../../constants/chat-agent-fields.constant";
import { ToolsConfigField } from "../fields-for-form/ToolsConfigField";
import { ChatActionsSection } from "./ChatActionsSection";
import { ChatEngineSection } from "./ChatEngineSection";
import { ChatPromptSection } from "./ChatPromptSection";

/** Every settings tab of the chat agent, laid out like the voice agent's. Tab ids are the node config's field categories. */
export const ChatAgentSections = ({ hasField }: { hasField: (name: string) => boolean }) => (
  <>
    <ChatPromptSection tab="Prompt" />
    <ChatEngineSection tab="Engine" />
    <VoiceBuilderSection id="Context" intro={null}>
      <ContextStages
        session="chat"
        fields={{
          knowledgeBases: CHAT_AGENT_FIELDS.knowledgeBases,
          skills: CHAT_AGENT_FIELDS.skills,
          memory: CHAT_AGENT_FIELDS.memory,
        }}
        hasField={hasField}
      />
    </VoiceBuilderSection>
    <VoiceBuilderSection
      id="Tools"
      intro={
        <div className="space-y-1">
          <VoiceTabHeading label="Tools" title="What the agent can do during a chat" />
          <p className="text-hint text-muted-foreground">
            Each tool connects to an app with a credential, limited to the actions you pick.
          </p>
        </div>
      }
    >
      <ToolsConfigField name={CHAT_AGENT_FIELDS.tools} hideGroup offerRunPython />
    </VoiceBuilderSection>
    <ChatActionsSection tab="Other" />
  </>
);
