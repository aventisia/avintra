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

        var normalized = new string(capability
            .Trim()
            .Where(character => character != '_' && character != '-' && !char.IsWhiteSpace(character))
            .ToArray());
        if (normalized.Length == 0)
            return null;

        var unsigned = normalized[0] is '+' or '-' ? normalized[1..] : normalized;
        if (unsigned.Length == 0 || unsigned.All(char.IsDigit))
            return null;

        return Enum.TryParse<ModelCapabilityEnum>(normalized, true, out var parsed)
            && Enum.IsDefined(typeof(ModelCapabilityEnum), parsed)
                ? parsed
                : null;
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

    /// <summary>
    /// Whether an enabled tenant provider authorizes a model call for the requested provider, model and capability.
    /// </summary>
    public static bool IsModelCallAuthorized(
        WorkspaceAPIs.Entities.TenantModelProvider provider,
        string? requestedProvider,
        string? requestedModel,
        string? requestedCapability)
    {
        if (provider.IsDisabled
            || string.IsNullOrWhiteSpace(requestedProvider)
            || string.IsNullOrWhiteSpace(requestedModel)
            || string.IsNullOrWhiteSpace(requestedCapability))
            return false;

        if (ParseCapability(requestedCapability) is not ModelCapabilityEnum requestedCapabilityEnum)
            return false;

        if (!string.Equals(
                NormalizeProviderKey(provider.ProviderType.ToString()),
                NormalizeProviderKey(requestedProvider),
                StringComparison.Ordinal))
            return false;

        var normalizedRequestedModel = ToModelId(requestedProvider, requestedModel);
        if (string.IsNullOrWhiteSpace(normalizedRequestedModel))
            return false;

        if (provider.EnabledModels is { Count: > 0 })
        {
            return provider.EnabledModels.Any(model =>
                !string.IsNullOrWhiteSpace(model.ModelId)
                && IsStoredCapabilityAllowed(model.Capability, model.ModelId, requestedCapabilityEnum)
                && string.Equals(
                    ToModelId(requestedProvider, model.ModelId),
                    normalizedRequestedModel,
                    StringComparison.OrdinalIgnoreCase));
        }

        if (requestedCapabilityEnum != ModelCapabilityEnum.Text)
            return false;

        return provider.EnabledModelIds.Any(modelId =>
            !string.IsNullOrWhiteSpace(modelId)
            && IsChatModelId(modelId)
            && string.Equals(
                ToModelId(requestedProvider, modelId),
                normalizedRequestedModel,
                StringComparison.OrdinalIgnoreCase));
    }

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
        LLMProviderTypesEnum.Xai => "xai",
        _ => null,
    };

    /// <summary>
    /// Strips the provider's catalog prefixes and a legacy token-limit suffix from a model ID.
    /// </summary>
    public static string ToModelId(string provider, string modelId)
    {
        var trimmed = modelId.Trim();
        var prefix = GetModelIdPrefixes(provider).FirstOrDefault(p =>
            trimmed.StartsWith($"{p}/", StringComparison.OrdinalIgnoreCase));
        var unprefixed = prefix is null ? trimmed : trimmed[(prefix.Length + 1)..];
        return LegacyLimitSuffixPattern.Replace(unprefixed, string.Empty);
    }

    private static bool IsStoredCapabilityAllowed(
        string? storedCapability,
        string modelId,
        ModelCapabilityEnum requestedCapability)
    {
        if (string.IsNullOrWhiteSpace(storedCapability))
            return requestedCapability == ModelCapabilityEnum.Text && IsChatModelId(modelId);

        if (ParseCapability(storedCapability) is not ModelCapabilityEnum storedCapabilityEnum)
            return false;

        // IMPORTANT NOTE: Studio's image operation chooses generation or editing by
        // reference presence, so one enabled image model must authorize both image capabilities.
        return storedCapabilityEnum == requestedCapability
            || (storedCapabilityEnum == ModelCapabilityEnum.ImageGeneration && requestedCapability == ModelCapabilityEnum.ImageEdit)
            || (storedCapabilityEnum == ModelCapabilityEnum.ImageEdit && requestedCapability == ModelCapabilityEnum.ImageGeneration);
    }

    private static string NormalizeProviderKey(string? provider)
    {
        if (string.IsNullOrWhiteSpace(provider))
            return string.Empty;

        var compact = new string(provider
            .Trim()
            .ToLowerInvariant()
            .Where(char.IsLetterOrDigit)
            .ToArray());
        return ProviderAliases.GetValueOrDefault(compact) ?? compact;
    }

    private static string[] GetModelIdPrefixes(string provider)
    {
        var trimmedProvider = provider.Trim();
        var normalizedProvider = NormalizeProviderKey(trimmedProvider);
        var prefixes = new List<string>();

        void AddPrefix(string? value)
        {
            if (!string.IsNullOrWhiteSpace(value)
                && !prefixes.Contains(value, StringComparer.OrdinalIgnoreCase))
                prefixes.Add(value);
        }

        AddPrefix(trimmedProvider);
        AddPrefix(normalizedProvider);
        if (normalizedProvider == "gemini")
        {
            foreach (var alias in new[] { "googlegemini", "gemini", "google", "googleai", "google_gemini" })
                AddPrefix(alias);
        }
        if (normalizedProvider == "vertexai")
        {
            foreach (var alias in new[] { "vertexai", "vertex_ai", "vertex" })
                AddPrefix(alias);
        }
        if (normalizedProvider == "bedrock")
        {
            foreach (var alias in new[] { "bedrock", "amazon_nova", "amazon-nova", "amazonnova" })
                AddPrefix(alias);
        }

        return prefixes.ToArray();
    }

    private static readonly Dictionary<string, string> ProviderAliases = new(StringComparer.Ordinal)
    {
        // IMPORTANT NOTE: Pipeline aliases must match the stored provider enum after compacting.
        ["google"] = "gemini",
        ["googlegemini"] = "gemini",
        ["googleai"] = "gemini",
        ["vertex"] = "vertexai",
        ["amazonnova"] = "bedrock",
    };

    private static readonly Regex NonChatModelIdPattern = new(
        "embed|tts|whisper|transcribe|dall-e|imagen|image|realtime|moderation|rerank|scribe|eleven_",
        RegexOptions.IgnoreCase | RegexOptions.Compiled);

    private static readonly Regex LegacyLimitSuffixPattern = new(@"/\d+$", RegexOptions.Compiled);
}
