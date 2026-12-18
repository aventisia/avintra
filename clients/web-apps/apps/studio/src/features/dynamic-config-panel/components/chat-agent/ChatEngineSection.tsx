import { BrainIcon, EarIcon, SpeakerHighIcon } from "@phosphor-icons/react";
import { useWatch } from "react-hook-form";

import { VoiceBuilderSection } from "@/features/voice-builder/components/VoiceBuilderSection";
import { VoiceStage } from "@/features/voice-builder/components/VoiceStage";
import { VoiceTabHeading } from "@/features/voice-builder/components/VoiceTabHeading";

import { CHAT_AGENT_FIELDS } from "../../constants/chat-agent-fields.constant";
import { ModelConfigField } from "../fields-for-form/ModelConfigField";

/** Engine tab: the language model, then the optional speech models, on one rail. */
export const ChatEngineSection = ({ tab }: { tab: string }) => {
  const [languageModel, speechToText, textToSpeech] = useWatch({
    name: [
      `${CHAT_AGENT_FIELDS.languageModel}.model`,
      `${CHAT_AGENT_FIELDS.speechToText}.model`,
      `${CHAT_AGENT_FIELDS.textToSpeech}.model`,
    ],
  });

  return (
    <VoiceBuilderSection
      id={tab}
      intro={
        <div className="space-y-1">
          <VoiceTabHeading label="Engine" title="How the agent thinks, hears, and speaks" />
          <p className="text-hint text-muted-foreground">
            The agent needs a language model. Speech models are optional.
          </p>
        </div>
      }
    >
      <ol aria-label="Chat stages" className="pt-1">
        <VoiceStage
          Icon={BrainIcon}
          tone="primary"
          role="Thinks"
          title="Language model"
          description="Reads the conversation and writes the reply."
          hasNext
          mark={languageModel ? "ready" : "todo"}
        >
          <ModelConfigField
            name={CHAT_AGENT_FIELDS.languageModel}
            showJsonOutput={false}
            hideGroup
            inline
          />
        </VoiceStage>
        <VoiceStage
          Icon={EarIcon}
          tone="sky"
          role="Hears"
          title="Speech-to-text"
          description="Turns what the user says into text."
          hasNext
          mark={speechToText ? "ready" : "idle"}
        >
          <ModelConfigField
            name={CHAT_AGENT_FIELDS.speechToText}
            specialty="stt"
            showJsonOutput={false}
            hideByok
            hideGroup
            inline
          />
        </VoiceStage>
        <VoiceStage
          Icon={SpeakerHighIcon}
          tone="magenta"
          role="Speaks"
          title="Text-to-speech"
          description="Reads the reply aloud."
          mark={textToSpeech ? "ready" : "idle"}
        >
          <ModelConfigField
            name={CHAT_AGENT_FIELDS.textToSpeech}
            specialty="tts"
            showJsonOutput={false}
            hideByok
            hideGroup
            inline
          />
        </VoiceStage>
      </ol>
    </VoiceBuilderSection>
  );
};
