import type { PromptGenerationTarget } from "../dtos/chat-agent-prompt-dto";

const NODE_PROMPT_ACTIONS: Record<
  string,
  { promptTarget: PromptGenerationTarget; height: string }
> = {
  CreateImageAIAgent: { promptTarget: "ImageAgentPrompt", height: "16rem" },
  CreateInferencingAIAgent: { promptTarget: "TextAgentPrompt", height: "20rem" },
};

export const resolvePromptAction = (
  nodeName: string | undefined,
  isChatAgent: boolean,
): { promptTarget?: PromptGenerationTarget; height?: string } => {
  const nodeAction = nodeName ? NODE_PROMPT_ACTIONS[nodeName] : undefined;
  if (nodeAction) return nodeAction;
  return isChatAgent ? { promptTarget: "ChatAgentSystemPrompt" } : {};
};
