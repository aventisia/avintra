/** A published chat agent as a Home chat runs it. */
export interface AssistChatAgentDto {
  /** Unique identifier of the agent's flow version. */
  flowVersionId: string;

  /** The agent's name. */
  name: string;

  /** The agent's description. */
  description?: string | null;

  /** LiteLLM provider of the agent's configured model, or null when it cannot be read. */
  modelProvider: string | null;

  /** The agent's configured model, or null when it cannot be read. */
  modelId: string | null;

  /** Default actions configured for the chat agent. */
  defaultActions?: string[];

  /** Skill names configured on the agent's Chat AI node. */
  skills?: string[];

  /** Whether the agent has the built-in "Run Python" action. */
  runsPython?: boolean;
}
