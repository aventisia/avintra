namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Data Transfer Object (DTO) representing a tenant-scoped model provider configuration,
/// including the selected credential and the list of enabled model identifiers.
/// </summary>
public class TenantModelProviderDto
{
    /// <summary>
    /// Gets or sets the unique identifier of the configuration record.
    /// Optional because the same DTO is used for insert and update.
    /// </summary>
    public Guid? Id { get; set; }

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
    /// Gets or sets the name of the vault credential associated with the provider.
    /// The Agent Builder stores and submits the resource NAME; the service resolves
    /// it to the CredentialId before persisting.
    /// </summary>
    public string? CredentialName { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether the credential is a space-level (legacy) credential rather than a tenant-level one.
    /// Informational only; not included in API requests.
    /// </summary>
    public bool? IsLegacyCredential { get; set; }

    /// <summary>
    /// Gets or sets the legacy base URL for self-hosted providers (e.g. Ollama).
    /// Retained for older configurations and the admin form; chat model resolution
    /// uses the provider credential instead.
    /// </summary>
    public string? ProviderUrl { get; set; }

    /// <summary>
    /// Gets or sets the list of model identifiers enabled for this provider.
    /// </summary>
    public List<string> EnabledModelIds { get; set; } = new();

    /// <summary>
    /// Gets or sets the list of enabled models together with their capabilities.
    /// </summary>
    public List<EnabledModelDto>? EnabledModels { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether the provider is disabled.
    /// Nullable to differentiate between 'true', 'false' and undefined.
    /// </summary>
    public bool? IsDisabled { get; set; }

    /// <summary>
    /// Gets or sets the username of the user who created the record.
    /// Informational only; not included in API requests.
    /// </summary>
    public string? CreatedBy { get; set; }

    /// <summary>
    /// Gets or sets the date and time when the record was created.
    /// Informational only; not included in API requests.
    /// </summary>
    public DateTimeOffset? CreatedOn { get; set; }

    /// <summary>
    /// Gets or sets the username of the user who last modified the record.
    /// Informational only; not included in API requests.
    /// </summary>
    public string? LastModifiedBy { get; set; }

    /// <summary>
    /// Gets or sets the date and time when the record was last modified.
    /// Informational only; not included in API requests.
    /// </summary>
    public DateTimeOffset? LastModifiedOn { get; set; }
}
