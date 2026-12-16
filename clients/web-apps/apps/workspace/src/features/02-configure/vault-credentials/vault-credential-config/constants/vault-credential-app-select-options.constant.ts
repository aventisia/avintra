import { modelProviderDefinitions } from "@/features/05-tenant-admin/model-providers/constants/model-provider-definitions";

import { VaultCredentialAppsEnum } from "../../enums/vault-credential-apps.enum";
import {
  type CorsairIntegrationCatalogEntry,
  getCachedCorsairCatalog,
} from "./corsair-integration-catalog-loader.util";
import { isOAuthCredentialType } from "./vault-credential-oauth-types.constant";

export const vaultCredentialAppsSelectOptions: Record<string, { label: string; value: string }> = {
  [VaultCredentialAppsEnum.OpenAI]: { label: "OpenAI", value: "OpenAI" },
  [VaultCredentialAppsEnum.AWS]: { label: "AWS", value: "AWS" },
  [VaultCredentialAppsEnum.Twilio]: { label: "Twilio", value: "Twilio" },
  [VaultCredentialAppsEnum.SendGrid]: { label: "SendGrid", value: "SendGrid" },
  [VaultCredentialAppsEnum.GitHub]: { label: "GitHub", value: "GitHub" },
  [VaultCredentialAppsEnum.GeneralCredentials]: {
    label: "General credentials",
    value: "GeneralCredentials",
  },
  [VaultCredentialAppsEnum.GoogleGemini]: { label: "Google Gemini", value: "GoogleGemini" },
  [VaultCredentialAppsEnum.OpenRouter]: { label: "OpenRouter", value: "OpenRouter" },
  [VaultCredentialAppsEnum.ElevenLabs]: { label: "ElevenLabs", value: "ElevenLabs" },
  [VaultCredentialAppsEnum.AzureStorage]: { label: "Azure Storage", value: "AzureStorage" },
  [VaultCredentialAppsEnum.ConnectionString]: {
    label: "Connection string",
    value: "ConnectionString",
  },
  [VaultCredentialAppsEnum.Qdrant]: { label: "Qdrant", value: "Qdrant" },
  [VaultCredentialAppsEnum.Anthropic]: { label: "Anthropic", value: "Anthropic" },
  [VaultCredentialAppsEnum.CustomApiTool]: { label: "Custom API tool", value: "CustomApiTool" },
  [VaultCredentialAppsEnum.Ollama]: { label: "Ollama on-prem", value: "Ollama" },
  [VaultCredentialAppsEnum.OllamaCloud]: { label: "Ollama Cloud", value: "OllamaCloud" },
  [VaultCredentialAppsEnum.Groq]: { label: "Groq", value: "Groq" },
  [VaultCredentialAppsEnum.Bedrock]: { label: "Bedrock", value: "Bedrock" },
  [VaultCredentialAppsEnum.Mistral]: { label: "Mistral", value: "Mistral" },
  [VaultCredentialAppsEnum.Excel]: { label: "Excel", value: "Excel" },

  // --- Individual LiteLLM provider types (generated) ---
  [VaultCredentialAppsEnum.A2a]: { label: "A2a", value: "A2a" },
  [VaultCredentialAppsEnum.A2aAgent]: { label: "A2aAgent", value: "A2aAgent" },
  [VaultCredentialAppsEnum.Ai21]: { label: "Ai21", value: "Ai21" },
  [VaultCredentialAppsEnum.Ai21Chat]: { label: "Ai21Chat", value: "Ai21Chat" },
  [VaultCredentialAppsEnum.Aiml]: { label: "Aiml", value: "Aiml" },
  [VaultCredentialAppsEnum.AiohttpOpenai]: { label: "AiohttpOpenai", value: "AiohttpOpenai" },
  [VaultCredentialAppsEnum.AmazonNova]: { label: "AmazonNova", value: "AmazonNova" },
  [VaultCredentialAppsEnum.AnthropicText]: { label: "AnthropicText", value: "AnthropicText" },
  [VaultCredentialAppsEnum.Apertis]: { label: "Apertis", value: "Apertis" },
  [VaultCredentialAppsEnum.Assemblyai]: { label: "Assemblyai", value: "Assemblyai" },
  [VaultCredentialAppsEnum.AutoRouter]: { label: "AutoRouter", value: "AutoRouter" },
  [VaultCredentialAppsEnum.AwsPolly]: { label: "AwsPolly", value: "AwsPolly" },
  [VaultCredentialAppsEnum.Azure]: { label: "Azure", value: "Azure" },
  [VaultCredentialAppsEnum.AzureAi]: { label: "AzureAi", value: "AzureAi" },
  [VaultCredentialAppsEnum.AzureText]: { label: "AzureText", value: "AzureText" },
  [VaultCredentialAppsEnum.Baseten]: { label: "Baseten", value: "Baseten" },
  [VaultCredentialAppsEnum.BedrockMantle]: { label: "BedrockMantle", value: "BedrockMantle" },
  [VaultCredentialAppsEnum.BlackForestLabs]: { label: "BlackForestLabs", value: "BlackForestLabs" },
  [VaultCredentialAppsEnum.Bytez]: { label: "Bytez", value: "Bytez" },
  [VaultCredentialAppsEnum.Cerebras]: { label: "Cerebras", value: "Cerebras" },
  [VaultCredentialAppsEnum.CharityEngine]: { label: "CharityEngine", value: "CharityEngine" },
  [VaultCredentialAppsEnum.Chatgpt]: { label: "Chatgpt", value: "Chatgpt" },
  [VaultCredentialAppsEnum.Chutes]: { label: "Chutes", value: "Chutes" },
  [VaultCredentialAppsEnum.Clarifai]: { label: "Clarifai", value: "Clarifai" },
  [VaultCredentialAppsEnum.Cloudflare]: { label: "Cloudflare", value: "Cloudflare" },
  [VaultCredentialAppsEnum.Codestral]: { label: "Codestral", value: "Codestral" },
  [VaultCredentialAppsEnum.Cohere]: { label: "Cohere", value: "Cohere" },
  [VaultCredentialAppsEnum.CohereChat]: { label: "CohereChat", value: "CohereChat" },
  [VaultCredentialAppsEnum.Cometapi]: { label: "Cometapi", value: "Cometapi" },
  [VaultCredentialAppsEnum.Compactifai]: { label: "Compactifai", value: "Compactifai" },
  [VaultCredentialAppsEnum.Cursor]: { label: "Cursor", value: "Cursor" },
  [VaultCredentialAppsEnum.Custom]: { label: "Custom", value: "Custom" },
  [VaultCredentialAppsEnum.CustomOpenai]: { label: "CustomOpenai", value: "CustomOpenai" },
  [VaultCredentialAppsEnum.Darkbloom]: { label: "Darkbloom", value: "Darkbloom" },
  [VaultCredentialAppsEnum.Dashscope]: { label: "Dashscope", value: "Dashscope" },
  [VaultCredentialAppsEnum.Databricks]: { label: "Databricks", value: "Databricks" },
  [VaultCredentialAppsEnum.Datarobot]: { label: "Datarobot", value: "Datarobot" },
  [VaultCredentialAppsEnum.Deepgram]: { label: "Deepgram", value: "Deepgram" },
  [VaultCredentialAppsEnum.Deepinfra]: { label: "Deepinfra", value: "Deepinfra" },
  [VaultCredentialAppsEnum.Deepseek]: { label: "Deepseek", value: "Deepseek" },
  [VaultCredentialAppsEnum.DockerModelRunner]: {
    label: "DockerModelRunner",
    value: "DockerModelRunner",
  },
  [VaultCredentialAppsEnum.Dotprompt]: { label: "Dotprompt", value: "Dotprompt" },
  [VaultCredentialAppsEnum.Empower]: { label: "Empower", value: "Empower" },
  [VaultCredentialAppsEnum.FalAi]: { label: "FalAi", value: "FalAi" },
  [VaultCredentialAppsEnum.FeatherlessAi]: { label: "FeatherlessAi", value: "FeatherlessAi" },
  [VaultCredentialAppsEnum.FireworksAi]: { label: "FireworksAi", value: "FireworksAi" },
  [VaultCredentialAppsEnum.Friendliai]: { label: "Friendliai", value: "Friendliai" },
  [VaultCredentialAppsEnum.Galadriel]: { label: "Galadriel", value: "Galadriel" },
  [VaultCredentialAppsEnum.Gdc]: { label: "Gdc", value: "Gdc" },
  [VaultCredentialAppsEnum.Gigachat]: { label: "Gigachat", value: "Gigachat" },
  [VaultCredentialAppsEnum.GithubCopilot]: { label: "GithubCopilot", value: "GithubCopilot" },
  [VaultCredentialAppsEnum.GradientAi]: { label: "GradientAi", value: "GradientAi" },
  [VaultCredentialAppsEnum.Helicone]: { label: "Helicone", value: "Helicone" },
  [VaultCredentialAppsEnum.Heroku]: { label: "Heroku", value: "Heroku" },
  [VaultCredentialAppsEnum.HostedVllm]: { label: "HostedVllm", value: "HostedVllm" },
  [VaultCredentialAppsEnum.Huggingface]: { label: "Huggingface", value: "Huggingface" },
  [VaultCredentialAppsEnum.Humanloop]: { label: "Humanloop", value: "Humanloop" },
  [VaultCredentialAppsEnum.Hyperbolic]: { label: "Hyperbolic", value: "Hyperbolic" },
  [VaultCredentialAppsEnum.Inception]: { label: "Inception", value: "Inception" },
  [VaultCredentialAppsEnum.Infinity]: { label: "Infinity", value: "Infinity" },
  [VaultCredentialAppsEnum.JinaAi]: { label: "JinaAi", value: "JinaAi" },
  [VaultCredentialAppsEnum.LambdaAi]: { label: "LambdaAi", value: "LambdaAi" },
  [VaultCredentialAppsEnum.Langflow]: { label: "Langflow", value: "Langflow" },
  [VaultCredentialAppsEnum.Langfuse]: { label: "Langfuse", value: "Langfuse" },
  [VaultCredentialAppsEnum.Langgraph]: { label: "Langgraph", value: "Langgraph" },
  [VaultCredentialAppsEnum.Lemonade]: { label: "Lemonade", value: "Lemonade" },
  [VaultCredentialAppsEnum.Libertai]: { label: "Libertai", value: "Libertai" },
  [VaultCredentialAppsEnum.LitellmAgent]: { label: "LitellmAgent", value: "LitellmAgent" },
  [VaultCredentialAppsEnum.LitellmProxy]: { label: "LitellmProxy", value: "LitellmProxy" },
  [VaultCredentialAppsEnum.Llamafile]: { label: "Llamafile", value: "Llamafile" },
  [VaultCredentialAppsEnum.LmStudio]: { label: "LmStudio", value: "LmStudio" },
  [VaultCredentialAppsEnum.Manus]: { label: "Manus", value: "Manus" },
  [VaultCredentialAppsEnum.Maritalk]: { label: "Maritalk", value: "Maritalk" },
  [VaultCredentialAppsEnum.Meta]: { label: "Meta", value: "Meta" },
  [VaultCredentialAppsEnum.MetaLlama]: { label: "MetaLlama", value: "MetaLlama" },
  [VaultCredentialAppsEnum.Milvus]: { label: "Milvus", value: "Milvus" },
  [VaultCredentialAppsEnum.Minimax]: { label: "Minimax", value: "Minimax" },
  [VaultCredentialAppsEnum.Modelscope]: { label: "Modelscope", value: "Modelscope" },
  [VaultCredentialAppsEnum.Moonshot]: { label: "Moonshot", value: "Moonshot" },
  [VaultCredentialAppsEnum.Morph]: { label: "Morph", value: "Morph" },
  [VaultCredentialAppsEnum.NanoGpt]: { label: "NanoGpt", value: "NanoGpt" },
  [VaultCredentialAppsEnum.Nebius]: { label: "Nebius", value: "Nebius" },
  [VaultCredentialAppsEnum.Neosantara]: { label: "Neosantara", value: "Neosantara" },
  [VaultCredentialAppsEnum.NlpCloud]: { label: "NlpCloud", value: "NlpCloud" },
  [VaultCredentialAppsEnum.Novita]: { label: "Novita", value: "Novita" },
  [VaultCredentialAppsEnum.Nscale]: { label: "Nscale", value: "Nscale" },
  [VaultCredentialAppsEnum.NvidiaNim]: { label: "NvidiaNim", value: "NvidiaNim" },
  [VaultCredentialAppsEnum.NvidiaRiva]: { label: "NvidiaRiva", value: "NvidiaRiva" },
  [VaultCredentialAppsEnum.Oci]: { label: "Oci", value: "Oci" },
  [VaultCredentialAppsEnum.OllamaChat]: { label: "OllamaChat", value: "OllamaChat" },
  [VaultCredentialAppsEnum.Oobabooga]: { label: "Oobabooga", value: "Oobabooga" },
  [VaultCredentialAppsEnum.OpenaiLike]: { label: "OpenaiLike", value: "OpenaiLike" },
  [VaultCredentialAppsEnum.Ovhcloud]: { label: "Ovhcloud", value: "Ovhcloud" },
  [VaultCredentialAppsEnum.Parasail]: { label: "Parasail", value: "Parasail" },
  [VaultCredentialAppsEnum.Perplexity]: { label: "Perplexity", value: "Perplexity" },
  [VaultCredentialAppsEnum.Petals]: { label: "Petals", value: "Petals" },
  [VaultCredentialAppsEnum.PgVector]: { label: "PgVector", value: "PgVector" },
  [VaultCredentialAppsEnum.Pinstripes]: { label: "Pinstripes", value: "Pinstripes" },
  [VaultCredentialAppsEnum.Poe]: { label: "Poe", value: "Poe" },
  [VaultCredentialAppsEnum.Predibase]: { label: "Predibase", value: "Predibase" },
  [VaultCredentialAppsEnum.Publicai]: { label: "Publicai", value: "Publicai" },
  [VaultCredentialAppsEnum.Ragflow]: { label: "Ragflow", value: "Ragflow" },
  [VaultCredentialAppsEnum.Recraft]: { label: "Recraft", value: "Recraft" },
  [VaultCredentialAppsEnum.Reducto]: { label: "Reducto", value: "Reducto" },
  [VaultCredentialAppsEnum.Replicate]: { label: "Replicate", value: "Replicate" },
  [VaultCredentialAppsEnum.Runwayml]: { label: "Runwayml", value: "Runwayml" },
  [VaultCredentialAppsEnum.S3Vectors]: { label: "S3Vectors", value: "S3Vectors" },
  [VaultCredentialAppsEnum.Sagemaker]: { label: "Sagemaker", value: "Sagemaker" },
  [VaultCredentialAppsEnum.SagemakerChat]: { label: "SagemakerChat", value: "SagemakerChat" },
  [VaultCredentialAppsEnum.SagemakerNova]: { label: "SagemakerNova", value: "SagemakerNova" },
  [VaultCredentialAppsEnum.Sambanova]: { label: "Sambanova", value: "Sambanova" },
  [VaultCredentialAppsEnum.Sap]: { label: "Sap", value: "Sap" },
  [VaultCredentialAppsEnum.Scaleway]: { label: "Scaleway", value: "Scaleway" },
  [VaultCredentialAppsEnum.Snowflake]: { label: "Snowflake", value: "Snowflake" },
  [VaultCredentialAppsEnum.Soniox]: { label: "Soniox", value: "Soniox" },
  [VaultCredentialAppsEnum.Stability]: { label: "Stability", value: "Stability" },
  [VaultCredentialAppsEnum.Synthetic]: { label: "Synthetic", value: "Synthetic" },
  [VaultCredentialAppsEnum.Tencent]: { label: "Tencent", value: "Tencent" },
  [VaultCredentialAppsEnum.Tensormesh]: { label: "Tensormesh", value: "Tensormesh" },
  [VaultCredentialAppsEnum.TextCompletionCodestral]: {
    label: "TextCompletionCodestral",
    value: "TextCompletionCodestral",
  },
  [VaultCredentialAppsEnum.TextCompletionInception]: {
    label: "TextCompletionInception",
    value: "TextCompletionInception",
  },
  [VaultCredentialAppsEnum.TextCompletionOpenai]: {
    label: "TextCompletionOpenai",
    value: "TextCompletionOpenai",
  },
  [VaultCredentialAppsEnum.TogetherAi]: { label: "TogetherAi", value: "TogetherAi" },
  [VaultCredentialAppsEnum.Topaz]: { label: "Topaz", value: "Topaz" },
  [VaultCredentialAppsEnum.Triton]: { label: "Triton", value: "Triton" },
  [VaultCredentialAppsEnum.V0]: { label: "V0", value: "V0" },
  [VaultCredentialAppsEnum.VercelAiGateway]: { label: "VercelAiGateway", value: "VercelAiGateway" },
  [VaultCredentialAppsEnum.VertexAi]: { label: "VertexAi", value: "VertexAi" },
  [VaultCredentialAppsEnum.VertexAiBeta]: { label: "VertexAiBeta", value: "VertexAiBeta" },
  [VaultCredentialAppsEnum.Vllm]: { label: "Vllm", value: "Vllm" },
  [VaultCredentialAppsEnum.Volcengine]: { label: "Volcengine", value: "Volcengine" },
  [VaultCredentialAppsEnum.Voyage]: { label: "Voyage", value: "Voyage" },
  [VaultCredentialAppsEnum.Wandb]: { label: "Wandb", value: "Wandb" },
  [VaultCredentialAppsEnum.Watsonx]: { label: "Watsonx", value: "Watsonx" },
  [VaultCredentialAppsEnum.WatsonxText]: { label: "WatsonxText", value: "WatsonxText" },
  [VaultCredentialAppsEnum.Xai]: { label: "Xai", value: "Xai" },
  [VaultCredentialAppsEnum.XiaomiMimo]: { label: "XiaomiMimo", value: "XiaomiMimo" },
  [VaultCredentialAppsEnum.Xinference]: { label: "Xinference", value: "Xinference" },
  [VaultCredentialAppsEnum.Zai]: { label: "Zai", value: "Zai" },
};

function mergedSelectOptions(): Record<string, { label: string; value: string }> {
  const merged: Record<string, { label: string; value: string }> = {
    ...vaultCredentialAppsSelectOptions,
  };
  for (const integration of getCachedCorsairCatalog() ?? []) {
    if (!(integration.vaultCredentialType in merged)) {
      merged[integration.vaultCredentialType] = {
        label: integration.providerName,
        value: integration.vaultCredentialType,
      };
    }
  }
  return merged;
}

function hiddenVaultCredentialTypes(catalog: CorsairIntegrationCatalogEntry[]): Set<string> {
  const configured = new Set(
    catalog
      .filter((integration) => integration.oauthConfig)
      .map((integration) => integration.vaultCredentialType),
  );
  return new Set(
    catalog
      .filter(
        (integration) =>
          integration.defaultAuthMode === "oauth_2" &&
          !configured.has(integration.vaultCredentialType),
      )
      .map((integration) => integration.vaultCredentialType),
  );
}

export function getVaultCredentialAppSelectOption(
  value: string | number | undefined,
): { label: string; value: string } | undefined {
  if (value === undefined) return undefined;
  return mergedSelectOptions()[value as string];
}

export function getDistinctVaultCredentialAppSelectOptions(): Array<{
  label: string;
  value: string;
}> {
  const seenProviders = new Set<string>();
  const hidden = hiddenVaultCredentialTypes(getCachedCorsairCatalog() ?? []);

  return Object.values(mergedSelectOptions()).filter((option) => {
    const providerKey = option.value.toLowerCase();
    if (hidden.has(option.value)) return false;
    if (seenProviders.has(providerKey)) return false;
    seenProviders.add(providerKey);
    return true;
  });
}

/**
 * App options for tenant-level credentials: the types the Models page can use
 * plus the OAuth apps personal connectors build on. The backend enforces the
 * same rule.
 */
export function getTenantVaultCredentialAppSelectOptions(): Array<{
  label: string;
  value: string;
}> {
  const modelTypes = new Set<string>(
    modelProviderDefinitions.map(
      (definition) => VaultCredentialAppsEnum[definition.vaultCredentialType],
    ),
  );
  return getDistinctVaultCredentialAppSelectOptions().filter(
    (option) => modelTypes.has(option.value) || isOAuthCredentialType(option.value),
  );
}
