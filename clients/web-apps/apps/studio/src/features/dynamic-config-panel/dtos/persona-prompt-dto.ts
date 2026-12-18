/** Prompt-generation templates that write Goal/Role/Instructions sections. */
export type PersonaPromptTarget = "VoiceAgentSystemPrompt" | "ChatAgentPersona";

export type PersonaPromptRequestDto = {
  /** Credit source type; persona generation is billed under Agent. */
  refType: "Agent";
  /** Selects the voice or chat persona template on the backend. */
  promptTarget: PersonaPromptTarget;
  /** Flow version id used as the generation reference. */
  refId: string;
  /** Flow name used as the generation reference. */
  refName: string;
  /** Concatenated Goal/Role/Instructions text; empty to request generated sections. */
  payload: string;
};
