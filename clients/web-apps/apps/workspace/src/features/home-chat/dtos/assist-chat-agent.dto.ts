/** A published chat agent as a Home chat runs it. */
export interface AssistChatAgentDto {
  /** Unique identifier of the agent's flow version. */
  flowVersionId: string;

  /** The agent's name. */
  name: string;

  /** LiteLLM provider of the agent's configured model, or null when it cannot be read. */
  modelProvider: string | null;

  /** The agent's configured model, or null when it cannot be read. */
  modelId: string | null;
}
