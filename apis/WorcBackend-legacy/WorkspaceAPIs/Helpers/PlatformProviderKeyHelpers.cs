namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Normalizes provider names so platform credentials, the model listing and the
/// chat pipeline agree on the key used for a provider.
/// </summary>
public static class PlatformProviderKeyHelpers
{
    private static readonly Dictionary<string, string> ProviderKeyAliases = new()
    {
        ["gemini"] = "googlegemini",
        ["google"] = "googlegemini",
        ["googleai"] = "googlegemini",
        ["vertex"] = "vertexai",
        ["amazonnova"] = "bedrock",
    };

    /// <summary>Returns the canonical provider key for a stored or runtime provider name.</summary>
    public static string Normalize(string provider)
    {
        var key = provider.Trim().ToLowerInvariant().Replace("_", string.Empty).Replace("-", string.Empty);
        return ProviderKeyAliases.GetValueOrDefault(key, key);
    }
}
