namespace WorkspaceAPIs.Features.TenantModelProvider.Helpers;

/// <summary>
/// Provides helpers for reading the capability stored for an enabled model.
/// </summary>
public static class EnabledModelHelpers
{
    /// <summary>
    /// Parses a stored capability string, returning null when it is empty or unknown.
    /// </summary>
    public static ModelCapabilityEnum? ParseCapability(string? capability)
    {
        if (string.IsNullOrWhiteSpace(capability))
            return null;

        return Enum.TryParse<ModelCapabilityEnum>(capability.Trim(), true, out var parsed) ? parsed : null;
    }

    /// <summary>
    /// Determines whether a model capability satisfies the requested capability.
    /// </summary>
    public static bool IsCapabilityMatch(ModelCapabilityEnum? modelCapability, ModelCapabilityEnum requestedCapability)
    {
        // IMPORTANT NOTE: Legacy enabled models have no capability; they default to Text.
        return modelCapability == requestedCapability
            || (requestedCapability == ModelCapabilityEnum.Text && modelCapability == null);
    }

    /// <summary>
    /// Reads the text model identifiers enabled for a provider, treating legacy
    /// models without a capability as text.
    /// </summary>
    public static IEnumerable<string> ReadTextModelIds(WorkspaceAPIs.Entities.TenantModelProvider provider)
    {
        if (provider.EnabledModels is { Count: > 0 })
        {
            return provider.EnabledModels
                .Where(m => !string.IsNullOrWhiteSpace(m.ModelId))
                .Where(m => string.Equals(m.Capability, "Text", StringComparison.OrdinalIgnoreCase)
                    || (string.IsNullOrWhiteSpace(m.Capability) && IsChatModelId(m.ModelId)))
                .Select(m => m.ModelId);
        }

        return provider.EnabledModelIds.Where(m => !string.IsNullOrWhiteSpace(m) && IsChatModelId(m));
    }

    /// <summary>
    /// Whether a model ID names a chat model rather than an embedding, speech or image model.
    /// </summary>
    public static bool IsChatModelId(string modelId) => !NonChatModelIdPattern.IsMatch(modelId);

    private static readonly Regex NonChatModelIdPattern = new(
        "embed|tts|whisper|transcribe|dall-e|imagen|image|realtime|moderation|rerank|scribe|eleven_",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    /// <summary>
    /// Maps a provider type to the LiteLLM provider name the chat pipeline accepts.
    /// </summary>
    public static string? ToPipelineProvider(LLMProviderTypesEnum providerType) => providerType switch
    {
        LLMProviderTypesEnum.OpenAI => "openai",
        LLMProviderTypesEnum.Ollama => "ollama",
        LLMProviderTypesEnum.Deepinfra => "deepinfra",
        LLMProviderTypesEnum.Gemini => "googlegemini",
        LLMProviderTypesEnum.OpenRouter => "openrouter",
        LLMProviderTypesEnum.Anthropic => "anthropic",
        _ => null,
    };

    /// <summary>
    /// Strips the provider's catalog prefixes and a legacy token-limit suffix from a model ID.
    /// </summary>
    public static string ToModelId(string provider, string modelId)
    {
        var trimmed = modelId.Trim();
        var prefixes = ModelIdPrefixes.GetValueOrDefault(provider) ?? new[] { provider };
        var prefix = prefixes.FirstOrDefault(p =>
            trimmed.StartsWith($"{p}/", StringComparison.OrdinalIgnoreCase));
        var unprefixed = prefix is null ? trimmed : trimmed[(prefix.Length + 1)..];
        return LegacyLimitSuffixPattern.Replace(unprefixed, string.Empty);
    }

    private static readonly Dictionary<string, string[]> ModelIdPrefixes = new(StringComparer.OrdinalIgnoreCase)
    {
        // IMPORTANT NOTE: Gemini catalogs prefix their models with gemini/, google/ or googleai/ while the pipeline provider is googlegemini.
        ["googlegemini"] = new[] { "googlegemini", "gemini", "google", "googleai" },
    };

    private static readonly Regex LegacyLimitSuffixPattern = new(@"/\d+$", RegexOptions.Compiled);
}
