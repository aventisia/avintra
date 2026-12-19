const PROVIDER_PREFIX_ALIASES: Record<string, readonly string[]> = {
  // IMPORTANT NOTE: Gemini catalogs prefix their models with gemini/, google/ or googleai/ while the pipeline provider is googlegemini.
  gemini: ["googlegemini", "google_gemini", "gemini", "google", "googleai"],
  vertexai: ["vertexai", "vertex_ai", "vertex"],
  bedrock: ["bedrock", "amazon_nova", "amazon-nova", "amazonnova"],
  ollamacloud: ["ollamacloud", "ollama_cloud", "ollama-cloud"],
};

const PROVIDER_ALIASES: Record<string, string> = {
  google: "gemini",
  googlegemini: "gemini",
  googleai: "gemini",
  vertex: "vertexai",
  amazonnova: "bedrock",
};

const compactProvider = (provider: string) =>
  provider
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");

const getProviderPrefixes = (pipelineProvider: string) => {
  const trimmed = pipelineProvider.trim();
  const compact = compactProvider(trimmed);
  const normalized = PROVIDER_ALIASES[compact] ?? compact;
  const prefixes = new Set<string>([trimmed, compact, normalized]);

  for (const alias of PROVIDER_PREFIX_ALIASES[normalized] ?? []) {
    prefixes.add(alias);
  }

  return [...prefixes].filter(Boolean);
};

/** Strips a provider alias prefix and a legacy token-limit suffix from a pipeline model ID. */
export const toPipelineModelId = (pipelineProvider: string, modelId: string) => {
  const trimmed = modelId.trim();
  const lower = trimmed.toLowerCase();
  const prefix = getProviderPrefixes(pipelineProvider).find((candidate) =>
    lower.startsWith(`${candidate.toLowerCase()}/`),
  );
  const unprefixed = prefix ? trimmed.slice(prefix.length + 1) : trimmed;
  return unprefixed.replace(/\/\d+$/, "");
};
