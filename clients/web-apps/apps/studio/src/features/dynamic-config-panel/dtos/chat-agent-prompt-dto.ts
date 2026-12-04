export type PromptGenerationTarget =
  "ChatAgentSystemPrompt" | "ImageAgentPrompt" | "VideoAgentPrompt";

export type ChatAgentPromptRequestDto = {
  /** Credit source type; prompt generation is billed under Agent. */
  refType: "Agent";
  /** Selects the prompt-generation template on the backend. */
  promptTarget: PromptGenerationTarget;
  /** Flow version id used as the generation reference. */
  refId: string;
  /** Flow name used as the generation reference. */
  refName: string;
  /** Current system prompt text; may be empty to request a generated sample. */
  payload: string;
};
