import { ModelProviderEnum } from "@avplatform/ui/enums";

/**
 * The providers shown first, most popular first: labs that train their own models, then the
 * hosts and gateways teams commonly reach other models through.
 */
export const POPULAR_MODEL_PROVIDERS: ModelProviderEnum[] = [
  ModelProviderEnum.OpenAI,
  ModelProviderEnum.Anthropic,
  ModelProviderEnum.Google,
  ModelProviderEnum.Mistral,
  ModelProviderEnum.Xai,
  ModelProviderEnum.Deepseek,
  ModelProviderEnum.Meta,
  ModelProviderEnum.Cohere,
  ModelProviderEnum.Moonshot,
  ModelProviderEnum.Zai,
  ModelProviderEnum.Minimax,
  ModelProviderEnum.Dashscope,
  ModelProviderEnum.Perplexity,
  ModelProviderEnum.ElevenLabs,
  ModelProviderEnum.Azure,
  ModelProviderEnum.Bedrock,
  ModelProviderEnum.VertexAi,
  ModelProviderEnum.OpenRouter,
  ModelProviderEnum.Ollama,
  ModelProviderEnum.OllamaCloud,
  ModelProviderEnum.Groq,
  ModelProviderEnum.TogetherAi,
  ModelProviderEnum.FireworksAi,
  ModelProviderEnum.Huggingface,
];
