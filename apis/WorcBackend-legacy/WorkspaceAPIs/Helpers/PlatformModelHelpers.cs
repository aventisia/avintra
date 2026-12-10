namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Resolves the platform's own default chat model and whether the platform can run it.
/// </summary>
public static class PlatformModelHelpers
{
    /// <summary>The provider and model the platform offers on its own credits.</summary>
    public sealed record PlatformModel(LLMProviderTypesEnum ProviderType, string Provider, string ModelId);

    /// <summary>
    /// Returns the platform default model when an environment key or a platform
    /// credential can run it, otherwise null.
    /// </summary>
    public static async Task<PlatformModel?> GetPlatformDefaultModelAsync(
        TenantDbContext tenantDbContext,
        EnvironmentConfig environmentConfig)
    {
        if (!string.IsNullOrWhiteSpace(environmentConfig.OpenAiApiKey)
            || await HasPlatformCredentialAsync(tenantDbContext, "openai"))
        {
            return new PlatformModel(LLMProviderTypesEnum.OpenAI, "openai", "gpt-4o-mini");
        }

        if (!string.IsNullOrWhiteSpace(environmentConfig.GeminiApiKey)
            || await HasPlatformCredentialAsync(tenantDbContext, "googlegemini"))
        {
            return new PlatformModel(LLMProviderTypesEnum.Gemini, "googlegemini", "gemini-2.5-flash-lite");
        }

        return null;
    }

    private static async Task<bool> HasPlatformCredentialAsync(TenantDbContext tenantDbContext, string provider)
    {
        var providerKey = PlatformProviderKeyHelpers.Normalize(provider);
        var types = await tenantDbContext.ReadOnlyPlatformVaultCredentials
            .AsNoTracking()
            .Select(w => w.Type)
            .ToListAsync();

        return types.Any(type => PlatformProviderKeyHelpers.Normalize(type) == providerKey);
    }
}
