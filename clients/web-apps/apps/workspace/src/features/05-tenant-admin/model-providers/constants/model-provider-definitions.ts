import { ModelProviderEnum } from "@avplatform/ui/enums";

import { VaultCredentialAppsEnum } from "@/features/02-configure/vault-credentials/enums/vault-credential-apps.enum";
import { vaultCredentialAppIconMapper } from "@/features/02-configure/vault-credentials/vault-credential-config/constants/vault-credential-app-icon-mapper.constant";

export interface ModelProviderDefinition {
  value: ModelProviderEnum;
  label: string;
  vaultCredentialType: VaultCredentialAppsEnum;
  description: string;
}

export const getProviderIconPath = (provider: ModelProviderDefinition): string =>
  vaultCredentialAppIconMapper[provider.vaultCredentialType];

export const modelProviderDefinitions: ModelProviderDefinition[] = [
  {
    value: ModelProviderEnum.OpenAI,
    label: "OpenAI",
    vaultCredentialType: VaultCredentialAppsEnum.OpenAI,
    description: "Enable OpenAI models such as GPT and embedding models.",
  },
  {
    value: ModelProviderEnum.Anthropic,
    label: "Anthropic",
    vaultCredentialType: VaultCredentialAppsEnum.Anthropic,
    description: "Enable Anthropic Claude models.",
  },
  {
    value: ModelProviderEnum.Google,
    label: "Google",
    vaultCredentialType: VaultCredentialAppsEnum.GoogleGemini,
    description: "Enable Google Gemini models.",
  },
  {
    value: ModelProviderEnum.OpenRouter,
    label: "OpenRouter",
    vaultCredentialType: VaultCredentialAppsEnum.OpenRouter,
    description: "Enable models aggregated through OpenRouter.",
  },
  {
    value: ModelProviderEnum.ElevenLabs,
    label: "ElevenLabs",
    vaultCredentialType: VaultCredentialAppsEnum.ElevenLabs,
    description: "Enable ElevenLabs speech and audio models.",
  },
  {
    value: ModelProviderEnum.Ollama,
    label: "Ollama on-prem",
    vaultCredentialType: VaultCredentialAppsEnum.Ollama,
    description: "Connect to a self-hosted Ollama server to use its local models.",
  },
  {
    value: ModelProviderEnum.OllamaCloud,
    label: "Ollama Cloud",
    vaultCredentialType: VaultCredentialAppsEnum.OllamaCloud,
    description: "Connect to Ollama Cloud to use its hosted models.",
  },
  {
    value: ModelProviderEnum.Groq,
    label: "Groq",
    vaultCredentialType: VaultCredentialAppsEnum.Groq,
    description: "Enable Groq LPU-accelerated models.",
  },
  {
    value: ModelProviderEnum.Bedrock,
    label: "Bedrock",
    vaultCredentialType: VaultCredentialAppsEnum.Bedrock,
    description: "Enable Amazon Bedrock foundation models.",
  },
  {
    value: ModelProviderEnum.Mistral,
    label: "Mistral",
    vaultCredentialType: VaultCredentialAppsEnum.Mistral,
    description: "Enable Mistral AI models.",
  },

  // --- Individual LiteLLM provider types (generated) ---
  {
    value: ModelProviderEnum.A2a,
    label: "A2a",
    vaultCredentialType: VaultCredentialAppsEnum.A2a,
    description: "Enable a2a models.",
  },
  {
    value: ModelProviderEnum.A2aAgent,
    label: "A2aAgent",
    vaultCredentialType: VaultCredentialAppsEnum.A2aAgent,
    description: "Enable a2a_agent models.",
  },
  {
    value: ModelProviderEnum.Ai21,
    label: "Ai21",
    vaultCredentialType: VaultCredentialAppsEnum.Ai21,
    description: "Enable ai21 models.",
  },
  {
    value: ModelProviderEnum.Ai21Chat,
    label: "Ai21Chat",
    vaultCredentialType: VaultCredentialAppsEnum.Ai21Chat,
    description: "Enable ai21_chat models.",
  },
  {
    value: ModelProviderEnum.Aiml,
    label: "Aiml",
    vaultCredentialType: VaultCredentialAppsEnum.Aiml,
    description: "Enable aiml models.",
  },
  {
    value: ModelProviderEnum.AiohttpOpenai,
    label: "AiohttpOpenai",
    vaultCredentialType: VaultCredentialAppsEnum.AiohttpOpenai,
    description: "Enable aiohttp_openai models.",
  },
  {
    value: ModelProviderEnum.AmazonNova,
    label: "AmazonNova",
    vaultCredentialType: VaultCredentialAppsEnum.AmazonNova,
    description: "Enable amazon_nova models.",
  },
  {
    value: ModelProviderEnum.AnthropicText,
    label: "AnthropicText",
    vaultCredentialType: VaultCredentialAppsEnum.AnthropicText,
    description: "Enable anthropic_text models.",
  },
  {
    value: ModelProviderEnum.Apertis,
    label: "Apertis",
    vaultCredentialType: VaultCredentialAppsEnum.Apertis,
    description: "Enable apertis models.",
  },
  {
    value: ModelProviderEnum.Assemblyai,
    label: "Assemblyai",
    vaultCredentialType: VaultCredentialAppsEnum.Assemblyai,
    description: "Enable assemblyai models.",
  },
  {
    value: ModelProviderEnum.AutoRouter,
    label: "AutoRouter",
    vaultCredentialType: VaultCredentialAppsEnum.AutoRouter,
    description: "Enable auto_router models.",
  },
  {
    value: ModelProviderEnum.AwsPolly,
    label: "AwsPolly",
    vaultCredentialType: VaultCredentialAppsEnum.AwsPolly,
    description: "Enable aws_polly models.",
  },
  {
    value: ModelProviderEnum.Azure,
    label: "Azure",
    vaultCredentialType: VaultCredentialAppsEnum.Azure,
    description: "Enable azure models.",
  },
  {
    value: ModelProviderEnum.AzureAi,
    label: "AzureAi",
    vaultCredentialType: VaultCredentialAppsEnum.AzureAi,
    description: "Enable azure_ai models.",
  },
  {
    value: ModelProviderEnum.AzureText,
    label: "AzureText",
    vaultCredentialType: VaultCredentialAppsEnum.AzureText,
    description: "Enable azure_text models.",
  },
  {
    value: ModelProviderEnum.Baseten,
    label: "Baseten",
    vaultCredentialType: VaultCredentialAppsEnum.Baseten,
    description: "Enable baseten models.",
  },
  {
    value: ModelProviderEnum.BedrockMantle,
    label: "BedrockMantle",
    vaultCredentialType: VaultCredentialAppsEnum.BedrockMantle,
    description: "Enable bedrock_mantle models.",
  },
  {
    value: ModelProviderEnum.BlackForestLabs,
    label: "BlackForestLabs",
    vaultCredentialType: VaultCredentialAppsEnum.BlackForestLabs,
    description: "Enable black_forest_labs models.",
  },
  {
    value: ModelProviderEnum.Bytez,
    label: "Bytez",
    vaultCredentialType: VaultCredentialAppsEnum.Bytez,
    description: "Enable bytez models.",
  },
  {
    value: ModelProviderEnum.Cerebras,
    label: "Cerebras",
    vaultCredentialType: VaultCredentialAppsEnum.Cerebras,
    description: "Enable cerebras models.",
  },
  {
    value: ModelProviderEnum.CharityEngine,
    label: "CharityEngine",
    vaultCredentialType: VaultCredentialAppsEnum.CharityEngine,
    description: "Enable charity_engine models.",
  },
  {
    value: ModelProviderEnum.Chatgpt,
    label: "Chatgpt",
    vaultCredentialType: VaultCredentialAppsEnum.Chatgpt,
    description: "Enable chatgpt models.",
  },
  {
    value: ModelProviderEnum.Chutes,
    label: "Chutes",
    vaultCredentialType: VaultCredentialAppsEnum.Chutes,
    description: "Enable chutes models.",
  },
  {
    value: ModelProviderEnum.Clarifai,
    label: "Clarifai",
    vaultCredentialType: VaultCredentialAppsEnum.Clarifai,
    description: "Enable clarifai models.",
  },
  {
    value: ModelProviderEnum.Cloudflare,
    label: "Cloudflare",
    vaultCredentialType: VaultCredentialAppsEnum.Cloudflare,
    description: "Enable cloudflare models.",
  },
  {
    value: ModelProviderEnum.Codestral,
    label: "Codestral",
    vaultCredentialType: VaultCredentialAppsEnum.Codestral,
    description: "Enable codestral models.",
  },
  {
    value: ModelProviderEnum.Cohere,
    label: "Cohere",
    vaultCredentialType: VaultCredentialAppsEnum.Cohere,
    description: "Enable cohere models.",
  },
  {
    value: ModelProviderEnum.CohereChat,
    label: "CohereChat",
    vaultCredentialType: VaultCredentialAppsEnum.CohereChat,
    description: "Enable cohere_chat models.",
  },
  {
    value: ModelProviderEnum.Cometapi,
    label: "Cometapi",
    vaultCredentialType: VaultCredentialAppsEnum.Cometapi,
    description: "Enable cometapi models.",
  },
  {
    value: ModelProviderEnum.Compactifai,
    label: "Compactifai",
    vaultCredentialType: VaultCredentialAppsEnum.Compactifai,
    description: "Enable compactifai models.",
  },
  {
    value: ModelProviderEnum.Cursor,
    label: "Cursor",
    vaultCredentialType: VaultCredentialAppsEnum.Cursor,
    description: "Enable cursor models.",
  },
  {
    value: ModelProviderEnum.Custom,
    label: "Custom",
    vaultCredentialType: VaultCredentialAppsEnum.Custom,
    description: "Enable custom models.",
  },
  {
    value: ModelProviderEnum.CustomOpenai,
    label: "CustomOpenai",
    vaultCredentialType: VaultCredentialAppsEnum.CustomOpenai,
    description: "Enable custom_openai models.",
  },
  {
    value: ModelProviderEnum.Darkbloom,
    label: "Darkbloom",
    vaultCredentialType: VaultCredentialAppsEnum.Darkbloom,
    description: "Enable darkbloom models.",
  },
  {
    value: ModelProviderEnum.Dashscope,
    label: "Dashscope",
    vaultCredentialType: VaultCredentialAppsEnum.Dashscope,
    description: "Enable dashscope models.",
  },
  {
    value: ModelProviderEnum.Databricks,
    label: "Databricks",
    vaultCredentialType: VaultCredentialAppsEnum.Databricks,
    description: "Enable databricks models.",
  },
  {
    value: ModelProviderEnum.Datarobot,
    label: "Datarobot",
    vaultCredentialType: VaultCredentialAppsEnum.Datarobot,
    description: "Enable datarobot models.",
  },
  {
    value: ModelProviderEnum.Deepgram,
    label: "Deepgram",
    vaultCredentialType: VaultCredentialAppsEnum.Deepgram,
    description: "Enable deepgram models.",
  },
  {
    value: ModelProviderEnum.Deepinfra,
    label: "Deepinfra",
    vaultCredentialType: VaultCredentialAppsEnum.Deepinfra,
    description: "Enable deepinfra models.",
  },
  {
    value: ModelProviderEnum.Deepseek,
    label: "Deepseek",
    vaultCredentialType: VaultCredentialAppsEnum.Deepseek,
    description: "Enable deepseek models.",
  },
  {
    value: ModelProviderEnum.DockerModelRunner,
    label: "DockerModelRunner",
    vaultCredentialType: VaultCredentialAppsEnum.DockerModelRunner,
    description: "Enable docker_model_runner models.",
  },
  {
    value: ModelProviderEnum.Dotprompt,
    label: "Dotprompt",
    vaultCredentialType: VaultCredentialAppsEnum.Dotprompt,
    description: "Enable dotprompt models.",
  },
  {
    value: ModelProviderEnum.Empower,
    label: "Empower",
    vaultCredentialType: VaultCredentialAppsEnum.Empower,
    description: "Enable empower models.",
  },
  {
    value: ModelProviderEnum.FalAi,
    label: "FalAi",
    vaultCredentialType: VaultCredentialAppsEnum.FalAi,
    description: "Enable fal_ai models.",
  },
  {
    value: ModelProviderEnum.FeatherlessAi,
    label: "FeatherlessAi",
    vaultCredentialType: VaultCredentialAppsEnum.FeatherlessAi,
    description: "Enable featherless_ai models.",
  },
  {
    value: ModelProviderEnum.FireworksAi,
    label: "FireworksAi",
    vaultCredentialType: VaultCredentialAppsEnum.FireworksAi,
    description: "Enable fireworks_ai models.",
  },
  {
    value: ModelProviderEnum.Friendliai,
    label: "Friendliai",
    vaultCredentialType: VaultCredentialAppsEnum.Friendliai,
    description: "Enable friendliai models.",
  },
  {
    value: ModelProviderEnum.Galadriel,
    label: "Galadriel",
    vaultCredentialType: VaultCredentialAppsEnum.Galadriel,
    description: "Enable galadriel models.",
  },
  {
    value: ModelProviderEnum.Gdc,
    label: "Gdc",
    vaultCredentialType: VaultCredentialAppsEnum.Gdc,
    description: "Enable gdc models.",
  },
  {
    value: ModelProviderEnum.Gigachat,
    label: "Gigachat",
    vaultCredentialType: VaultCredentialAppsEnum.Gigachat,
    description: "Enable gigachat models.",
  },
  {
    value: ModelProviderEnum.Github,
    label: "GitHub",
    vaultCredentialType: VaultCredentialAppsEnum.GitHub,
    description: "Enable GitHub models.",
  },
  {
    value: ModelProviderEnum.GithubCopilot,
    label: "GithubCopilot",
    vaultCredentialType: VaultCredentialAppsEnum.GithubCopilot,
    description: "Enable github_copilot models.",
  },
  {
    value: ModelProviderEnum.GradientAi,
    label: "GradientAi",
    vaultCredentialType: VaultCredentialAppsEnum.GradientAi,
    description: "Enable gradient_ai models.",
  },
  {
    value: ModelProviderEnum.Helicone,
    label: "Helicone",
    vaultCredentialType: VaultCredentialAppsEnum.Helicone,
    description: "Enable helicone models.",
  },
  {
    value: ModelProviderEnum.Heroku,
    label: "Heroku",
    vaultCredentialType: VaultCredentialAppsEnum.Heroku,
    description: "Enable heroku models.",
  },
  {
    value: ModelProviderEnum.HostedVllm,
    label: "HostedVllm",
    vaultCredentialType: VaultCredentialAppsEnum.HostedVllm,
    description: "Enable hosted_vllm models.",
  },
  {
    value: ModelProviderEnum.Huggingface,
    label: "Huggingface",
    vaultCredentialType: VaultCredentialAppsEnum.Huggingface,
    description: "Enable huggingface models.",
  },
  {
    value: ModelProviderEnum.Humanloop,
    label: "Humanloop",
    vaultCredentialType: VaultCredentialAppsEnum.Humanloop,
    description: "Enable humanloop models.",
  },
  {
    value: ModelProviderEnum.Hyperbolic,
    label: "Hyperbolic",
    vaultCredentialType: VaultCredentialAppsEnum.Hyperbolic,
    description: "Enable hyperbolic models.",
  },
  {
    value: ModelProviderEnum.Inception,
    label: "Inception",
    vaultCredentialType: VaultCredentialAppsEnum.Inception,
    description: "Enable inception models.",
  },
  {
    value: ModelProviderEnum.Infinity,
    label: "Infinity",
    vaultCredentialType: VaultCredentialAppsEnum.Infinity,
    description: "Enable infinity models.",
  },
  {
    value: ModelProviderEnum.JinaAi,
    label: "JinaAi",
    vaultCredentialType: VaultCredentialAppsEnum.JinaAi,
    description: "Enable jina_ai models.",
  },
  {
    value: ModelProviderEnum.LambdaAi,
    label: "LambdaAi",
    vaultCredentialType: VaultCredentialAppsEnum.LambdaAi,
    description: "Enable lambda_ai models.",
  },
  {
    value: ModelProviderEnum.Langflow,
    label: "Langflow",
    vaultCredentialType: VaultCredentialAppsEnum.Langflow,
    description: "Enable langflow models.",
  },
  {
    value: ModelProviderEnum.Langfuse,
    label: "Langfuse",
    vaultCredentialType: VaultCredentialAppsEnum.Langfuse,
    description: "Enable langfuse models.",
  },
  {
    value: ModelProviderEnum.Langgraph,
    label: "Langgraph",
    vaultCredentialType: VaultCredentialAppsEnum.Langgraph,
    description: "Enable langgraph models.",
  },
  {
    value: ModelProviderEnum.Lemonade,
    label: "Lemonade",
    vaultCredentialType: VaultCredentialAppsEnum.Lemonade,
    description: "Enable lemonade models.",
  },
  {
    value: ModelProviderEnum.Libertai,
    label: "Libertai",
    vaultCredentialType: VaultCredentialAppsEnum.Libertai,
    description: "Enable libertai models.",
  },
  {
    value: ModelProviderEnum.LitellmAgent,
    label: "LitellmAgent",
    vaultCredentialType: VaultCredentialAppsEnum.LitellmAgent,
    description: "Enable litellm_agent models.",
  },
  {
    value: ModelProviderEnum.LitellmProxy,
    label: "LitellmProxy",
    vaultCredentialType: VaultCredentialAppsEnum.LitellmProxy,
    description: "Enable litellm_proxy models.",
  },
  {
    value: ModelProviderEnum.Llamafile,
    label: "Llamafile",
    vaultCredentialType: VaultCredentialAppsEnum.Llamafile,
    description: "Enable llamafile models.",
  },
  {
    value: ModelProviderEnum.LmStudio,
    label: "LmStudio",
    vaultCredentialType: VaultCredentialAppsEnum.LmStudio,
    description: "Enable lm_studio models.",
  },
  {
    value: ModelProviderEnum.Manus,
    label: "Manus",
    vaultCredentialType: VaultCredentialAppsEnum.Manus,
    description: "Enable manus models.",
  },
  {
    value: ModelProviderEnum.Maritalk,
    label: "Maritalk",
    vaultCredentialType: VaultCredentialAppsEnum.Maritalk,
    description: "Enable maritalk models.",
  },
  {
    value: ModelProviderEnum.Meta,
    label: "Meta",
    vaultCredentialType: VaultCredentialAppsEnum.Meta,
    description: "Enable meta models.",
  },
  {
    value: ModelProviderEnum.MetaLlama,
    label: "MetaLlama",
    vaultCredentialType: VaultCredentialAppsEnum.MetaLlama,
    description: "Enable meta_llama models.",
  },
  {
    value: ModelProviderEnum.Milvus,
    label: "Milvus",
    vaultCredentialType: VaultCredentialAppsEnum.Milvus,
    description: "Enable milvus models.",
  },
  {
    value: ModelProviderEnum.Minimax,
    label: "Minimax",
    vaultCredentialType: VaultCredentialAppsEnum.Minimax,
    description: "Enable minimax models.",
  },
  {
    value: ModelProviderEnum.Modelscope,
    label: "Modelscope",
    vaultCredentialType: VaultCredentialAppsEnum.Modelscope,
    description: "Enable modelscope models.",
  },
  {
    value: ModelProviderEnum.Moonshot,
    label: "Moonshot",
    vaultCredentialType: VaultCredentialAppsEnum.Moonshot,
    description: "Enable moonshot models.",
  },
  {
    value: ModelProviderEnum.Morph,
    label: "Morph",
    vaultCredentialType: VaultCredentialAppsEnum.Morph,
    description: "Enable morph models.",
  },
  {
    value: ModelProviderEnum.NanoGpt,
    label: "NanoGpt",
    vaultCredentialType: VaultCredentialAppsEnum.NanoGpt,
    description: "Enable nano-gpt models.",
  },
  {
    value: ModelProviderEnum.Nebius,
    label: "Nebius",
    vaultCredentialType: VaultCredentialAppsEnum.Nebius,
    description: "Enable nebius models.",
  },
  {
    value: ModelProviderEnum.Neosantara,
    label: "Neosantara",
    vaultCredentialType: VaultCredentialAppsEnum.Neosantara,
    description: "Enable neosantara models.",
  },
  {
    value: ModelProviderEnum.NlpCloud,
    label: "NlpCloud",
    vaultCredentialType: VaultCredentialAppsEnum.NlpCloud,
    description: "Enable nlp_cloud models.",
  },
  {
    value: ModelProviderEnum.Novita,
    label: "Novita",
    vaultCredentialType: VaultCredentialAppsEnum.Novita,
    description: "Enable novita models.",
  },
  {
    value: ModelProviderEnum.Nscale,
    label: "Nscale",
    vaultCredentialType: VaultCredentialAppsEnum.Nscale,
    description: "Enable nscale models.",
  },
  {
    value: ModelProviderEnum.NvidiaNim,
    label: "NvidiaNim",
    vaultCredentialType: VaultCredentialAppsEnum.NvidiaNim,
    description: "Enable nvidia_nim models.",
  },
  {
    value: ModelProviderEnum.NvidiaRiva,
    label: "NvidiaRiva",
    vaultCredentialType: VaultCredentialAppsEnum.NvidiaRiva,
    description: "Enable nvidia_riva models.",
  },
  {
    value: ModelProviderEnum.Oci,
    label: "Oci",
    vaultCredentialType: VaultCredentialAppsEnum.Oci,
    description: "Enable oci models.",
  },
  {
    value: ModelProviderEnum.OllamaChat,
    label: "OllamaChat",
    vaultCredentialType: VaultCredentialAppsEnum.OllamaChat,
    description: "Enable ollama_chat models.",
  },
  {
    value: ModelProviderEnum.Oobabooga,
    label: "Oobabooga",
    vaultCredentialType: VaultCredentialAppsEnum.Oobabooga,
    description: "Enable oobabooga models.",
  },
  {
    value: ModelProviderEnum.OpenaiLike,
    label: "OpenaiLike",
    vaultCredentialType: VaultCredentialAppsEnum.OpenaiLike,
    description: "Enable openai_like models.",
  },
  {
    value: ModelProviderEnum.Ovhcloud,
    label: "Ovhcloud",
    vaultCredentialType: VaultCredentialAppsEnum.Ovhcloud,
    description: "Enable ovhcloud models.",
  },
  {
    value: ModelProviderEnum.Parasail,
    label: "Parasail",
    vaultCredentialType: VaultCredentialAppsEnum.Parasail,
    description: "Enable parasail models.",
  },
  {
    value: ModelProviderEnum.Perplexity,
    label: "Perplexity",
    vaultCredentialType: VaultCredentialAppsEnum.Perplexity,
    description: "Enable perplexity models.",
  },
  {
    value: ModelProviderEnum.Petals,
    label: "Petals",
    vaultCredentialType: VaultCredentialAppsEnum.Petals,
    description: "Enable petals models.",
  },
  {
    value: ModelProviderEnum.PgVector,
    label: "PgVector",
    vaultCredentialType: VaultCredentialAppsEnum.PgVector,
    description: "Enable pg_vector models.",
  },
  {
    value: ModelProviderEnum.Pinstripes,
    label: "Pinstripes",
    vaultCredentialType: VaultCredentialAppsEnum.Pinstripes,
    description: "Enable pinstripes models.",
  },
  {
    value: ModelProviderEnum.Poe,
    label: "Poe",
    vaultCredentialType: VaultCredentialAppsEnum.Poe,
    description: "Enable poe models.",
  },
  {
    value: ModelProviderEnum.Predibase,
    label: "Predibase",
    vaultCredentialType: VaultCredentialAppsEnum.Predibase,
    description: "Enable predibase models.",
  },
  {
    value: ModelProviderEnum.Publicai,
    label: "Publicai",
    vaultCredentialType: VaultCredentialAppsEnum.Publicai,
    description: "Enable publicai models.",
  },
  {
    value: ModelProviderEnum.Ragflow,
    label: "Ragflow",
    vaultCredentialType: VaultCredentialAppsEnum.Ragflow,
    description: "Enable ragflow models.",
  },
  {
    value: ModelProviderEnum.Recraft,
    label: "Recraft",
    vaultCredentialType: VaultCredentialAppsEnum.Recraft,
    description: "Enable recraft models.",
  },
  {
    value: ModelProviderEnum.Reducto,
    label: "Reducto",
    vaultCredentialType: VaultCredentialAppsEnum.Reducto,
    description: "Enable reducto models.",
  },
  {
    value: ModelProviderEnum.Replicate,
    label: "Replicate",
    vaultCredentialType: VaultCredentialAppsEnum.Replicate,
    description: "Enable replicate models.",
  },
  {
    value: ModelProviderEnum.Runwayml,
    label: "Runwayml",
    vaultCredentialType: VaultCredentialAppsEnum.Runwayml,
    description: "Enable runwayml models.",
  },
  {
    value: ModelProviderEnum.S3Vectors,
    label: "S3Vectors",
    vaultCredentialType: VaultCredentialAppsEnum.S3Vectors,
    description: "Enable s3_vectors models.",
  },
  {
    value: ModelProviderEnum.Sagemaker,
    label: "Sagemaker",
    vaultCredentialType: VaultCredentialAppsEnum.Sagemaker,
    description: "Enable sagemaker models.",
  },
  {
    value: ModelProviderEnum.SagemakerChat,
    label: "SagemakerChat",
    vaultCredentialType: VaultCredentialAppsEnum.SagemakerChat,
    description: "Enable sagemaker_chat models.",
  },
  {
    value: ModelProviderEnum.SagemakerNova,
    label: "SagemakerNova",
    vaultCredentialType: VaultCredentialAppsEnum.SagemakerNova,
    description: "Enable sagemaker_nova models.",
  },
  {
    value: ModelProviderEnum.Sambanova,
    label: "Sambanova",
    vaultCredentialType: VaultCredentialAppsEnum.Sambanova,
    description: "Enable sambanova models.",
  },
  {
    value: ModelProviderEnum.Sap,
    label: "Sap",
    vaultCredentialType: VaultCredentialAppsEnum.Sap,
    description: "Enable sap models.",
  },
  {
    value: ModelProviderEnum.Scaleway,
    label: "Scaleway",
    vaultCredentialType: VaultCredentialAppsEnum.Scaleway,
    description: "Enable scaleway models.",
  },
  {
    value: ModelProviderEnum.Snowflake,
    label: "Snowflake",
    vaultCredentialType: VaultCredentialAppsEnum.Snowflake,
    description: "Enable snowflake models.",
  },
  {
    value: ModelProviderEnum.Soniox,
    label: "Soniox",
    vaultCredentialType: VaultCredentialAppsEnum.Soniox,
    description: "Enable soniox models.",
  },
  {
    value: ModelProviderEnum.Stability,
    label: "Stability",
    vaultCredentialType: VaultCredentialAppsEnum.Stability,
    description: "Enable stability models.",
  },
  {
    value: ModelProviderEnum.Synthetic,
    label: "Synthetic",
    vaultCredentialType: VaultCredentialAppsEnum.Synthetic,
    description: "Enable synthetic models.",
  },
  {
    value: ModelProviderEnum.Tencent,
    label: "Tencent",
    vaultCredentialType: VaultCredentialAppsEnum.Tencent,
    description: "Enable tencent models.",
  },
  {
    value: ModelProviderEnum.Tensormesh,
    label: "Tensormesh",
    vaultCredentialType: VaultCredentialAppsEnum.Tensormesh,
    description: "Enable tensormesh models.",
  },
  {
    value: ModelProviderEnum.TextCompletionCodestral,
    label: "TextCompletionCodestral",
    vaultCredentialType: VaultCredentialAppsEnum.TextCompletionCodestral,
    description: "Enable text-completion-codestral models.",
  },
  {
    value: ModelProviderEnum.TextCompletionInception,
    label: "TextCompletionInception",
    vaultCredentialType: VaultCredentialAppsEnum.TextCompletionInception,
    description: "Enable text-completion-inception models.",
  },
  {
    value: ModelProviderEnum.TextCompletionOpenai,
    label: "TextCompletionOpenai",
    vaultCredentialType: VaultCredentialAppsEnum.TextCompletionOpenai,
    description: "Enable text-completion-openai models.",
  },
  {
    value: ModelProviderEnum.TogetherAi,
    label: "TogetherAi",
    vaultCredentialType: VaultCredentialAppsEnum.TogetherAi,
    description: "Enable together_ai models.",
  },
  {
    value: ModelProviderEnum.Topaz,
    label: "Topaz",
    vaultCredentialType: VaultCredentialAppsEnum.Topaz,
    description: "Enable topaz models.",
  },
  {
    value: ModelProviderEnum.Triton,
    label: "Triton",
    vaultCredentialType: VaultCredentialAppsEnum.Triton,
    description: "Enable triton models.",
  },
  {
    value: ModelProviderEnum.V0,
    label: "V0",
    vaultCredentialType: VaultCredentialAppsEnum.V0,
    description: "Enable v0 models.",
  },
  {
    value: ModelProviderEnum.VercelAiGateway,
    label: "VercelAiGateway",
    vaultCredentialType: VaultCredentialAppsEnum.VercelAiGateway,
    description: "Enable vercel_ai_gateway models.",
  },
  {
    value: ModelProviderEnum.VertexAi,
    label: "VertexAi",
    vaultCredentialType: VaultCredentialAppsEnum.VertexAi,
    description: "Enable vertex_ai models.",
  },
  {
    value: ModelProviderEnum.VertexAiBeta,
    label: "VertexAiBeta",
    vaultCredentialType: VaultCredentialAppsEnum.VertexAiBeta,
    description: "Enable vertex_ai_beta models.",
  },
  {
    value: ModelProviderEnum.Vllm,
    label: "Vllm",
    vaultCredentialType: VaultCredentialAppsEnum.Vllm,
    description: "Enable vllm models.",
  },
  {
    value: ModelProviderEnum.Volcengine,
    label: "Volcengine",
    vaultCredentialType: VaultCredentialAppsEnum.Volcengine,
    description: "Enable volcengine models.",
  },
  {
    value: ModelProviderEnum.Voyage,
    label: "Voyage",
    vaultCredentialType: VaultCredentialAppsEnum.Voyage,
    description: "Enable voyage models.",
  },
  {
    value: ModelProviderEnum.Wandb,
    label: "Wandb",
    vaultCredentialType: VaultCredentialAppsEnum.Wandb,
    description: "Enable wandb models.",
  },
  {
    value: ModelProviderEnum.Watsonx,
    label: "Watsonx",
    vaultCredentialType: VaultCredentialAppsEnum.Watsonx,
    description: "Enable watsonx models.",
  },
  {
    value: ModelProviderEnum.WatsonxText,
    label: "WatsonxText",
    vaultCredentialType: VaultCredentialAppsEnum.WatsonxText,
    description: "Enable watsonx_text models.",
  },
  {
    value: ModelProviderEnum.Xai,
    label: "Xai",
    vaultCredentialType: VaultCredentialAppsEnum.Xai,
    description: "Enable xai models.",
  },
  {
    value: ModelProviderEnum.XiaomiMimo,
    label: "XiaomiMimo",
    vaultCredentialType: VaultCredentialAppsEnum.XiaomiMimo,
    description: "Enable xiaomi_mimo models.",
  },
  {
    value: ModelProviderEnum.Xinference,
    label: "Xinference",
    vaultCredentialType: VaultCredentialAppsEnum.Xinference,
    description: "Enable xinference models.",
  },
  {
    value: ModelProviderEnum.Zai,
    label: "Zai",
    vaultCredentialType: VaultCredentialAppsEnum.Zai,
    description: "Enable zai models.",
  },
];

export const getVaultCredentialTypeForProvider = (providerType: ModelProviderEnum): string =>
  VaultCredentialAppsEnum[
    modelProviderDefinitions.find((p) => p.value === providerType)?.vaultCredentialType ??
      VaultCredentialAppsEnum.GeneralCredentials
  ];

const providerIcons = new Map<string, string>(
  modelProviderDefinitions.map((provider) => [provider.value, getProviderIconPath(provider)]),
);

/** Finds the provider definition for an address segment, ignoring case. */
export const findModelProviderDefinition = (segment?: string) =>
  segment
    ? modelProviderDefinitions.find((p) => p.value.toLowerCase() === segment.toLowerCase())
    : undefined;

export const getProviderIconByType = (
  providerType: ModelProviderEnum | string,
): string | undefined =>
  providerIcons.get(findModelProviderDefinition(providerType)?.value ?? providerType);
