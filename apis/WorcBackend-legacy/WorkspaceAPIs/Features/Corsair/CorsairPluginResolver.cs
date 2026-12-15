using AspNetToolkit.Enums;

namespace WorkspaceAPIs.Features.Corsair;

internal static class CorsairPluginResolver
{
    public static string? ResolveApiKeyPlugin(VaultCredentialTypesEnum type, CorsairConfigRepository configRepository)
    {
        var mappedPlugin = type switch
        {
            VaultCredentialTypesEnum.OpenAI => "openai",
            VaultCredentialTypesEnum.GoogleGemini => "gemini",
            VaultCredentialTypesEnum.OpenRouter => "openrouter",
            VaultCredentialTypesEnum.Anthropic => "anthropicadministrator",
            VaultCredentialTypesEnum.ElevenLabs => "elevenlabs",
            VaultCredentialTypesEnum.Groq => "groqcloud",
            VaultCredentialTypesEnum.Mistral => "mistral",
            VaultCredentialTypesEnum.GitHub => "github",
            VaultCredentialTypesEnum.SendGrid => "sendgrid",
            VaultCredentialTypesEnum.Resend => "resend",
            VaultCredentialTypesEnum.Twilio => "twilio",
            _ => null
        };

        if (mappedPlugin is not null)
        {
            return mappedPlugin;
        }

        // IMPORTANT NOTE: the generated plugin map lists every Corsair
        // integration, OAuth-only ones included. Those have no API-key shape,
        // so the fallback applies only outside the OAuth plugin map.
        var oauthPlugin = configRepository.GetOAuthPluginIdForVaultCredentialType(type.ToString());
        return string.IsNullOrWhiteSpace(oauthPlugin)
            ? configRepository.GetPluginIdForVaultCredentialType(type.ToString())
            : null;
    }

    /// <summary>
    /// Resolves the base OAuth plugin for a vault credential type through the generated catalog.
    /// </summary>
    public static string? ResolveOAuthPlugin(VaultCredentialTypesEnum type, CorsairConfigRepository configRepository) => type switch
    {
        VaultCredentialTypesEnum.Teams => "teams",
        VaultCredentialTypesEnum.Onedrive => "onedrive",
        VaultCredentialTypesEnum.Sharepoint => "sharepoint",
        _ => configRepository.GetOAuthPluginIdForVaultCredentialType(type.ToString())
    };

    /// <summary>
    /// Builds the per-credential plugin instance id the sidecar registers for OAuth
    /// credentials: <c>&lt;base-plugin&gt;__&lt;credential-id&gt;</c>.
    /// </summary>
    public static string ToPluginInstance(string basePluginId, Guid vaultCredentialId) =>
        $"{basePluginId.Trim().ToLowerInvariant()}__{vaultCredentialId:N}";
}
