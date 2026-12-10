namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents a tenant-scoped configuration for an external model provider.
/// Each row stores the selected credential and the list of enabled model identifiers
/// for a single provider, scoped to a tenant via <see cref="IMustHaveTenant"/>.
/// </summary>
[Table("ai_ModelProviders")]
public class TenantModelProvider : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the unique identifier for the tenant, enabling multi-tenancy support.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the type of the external model provider.
    /// </summary>
    public LLMProviderTypesEnum ProviderType { get; set; }

    /// <summary>
    /// Gets or sets the identifier of the vault credential associated with the provider.
    /// Required for Home chat to offer the provider's models; for URL-based providers
    /// (e.g. Ollama) the credential itself carries the URL.
    /// </summary>
    public Guid? CredentialId { get; set; }

    /// <summary>
    /// Gets or sets the legacy base URL for self-hosted providers (e.g. Ollama).
    /// Retained for older configurations and the admin form; chat model resolution
    /// uses the provider credential instead.
    /// </summary>
    public string? ProviderUrl { get; set; }

    /// <summary>
    /// Gets or sets the list of model identifiers enabled for this provider.
    /// Stored as a JSON column.
    /// </summary>
    public List<string> EnabledModelIds { get; set; } = new();

    /// <summary>
    /// Gets or sets the list of enabled models together with their capabilities.
    /// Stored as a JSON column.
    /// </summary>
    public List<EnabledModel> EnabledModels { get; set; } = new();
}
