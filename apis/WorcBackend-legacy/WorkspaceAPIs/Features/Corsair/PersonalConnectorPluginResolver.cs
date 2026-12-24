namespace WorkspaceAPIs.Features.Corsair;

public static class PersonalConnectorPluginResolver
{
    public static string? ResolveOAuthPlugin(
        VaultCredentialTypesEnum type,
        CorsairConfigRepository configRepository) =>
        configRepository.GetPersonalOAuthPluginIdForVaultCredentialType(type.ToString());

    public static string? ResolveApiKeyPlugin(
        VaultCredentialTypesEnum type,
        CorsairConfigRepository configRepository) =>
        configRepository.GetPersonalApiKeyPluginIdForVaultCredentialType(type.ToString());

    public static bool SupportsApiKey(
        VaultCredentialTypesEnum type,
        CorsairConfigRepository configRepository) =>
        ResolveApiKeyPlugin(type, configRepository) is not null;
}
