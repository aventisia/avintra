namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents a tool a user can add to their Home chat connector catalog.
/// </summary>
public class ConnectorToolDto
{
    /// <summary>
    /// Gets or sets the catalog entry identifier; null when the tool is not added.
    /// </summary>
    public Guid? UserToolId { get; set; }

    /// <summary>
    /// Gets or sets the platform or custom tool identifier.
    /// </summary>
    public Guid ToolId { get; set; }

    /// <summary>
    /// Gets or sets whether the tool is a library tool or a custom tool.
    /// </summary>
    public ComponentTypeEnum Type { get; set; }

    /// <summary>
    /// Gets or sets the tool name (max 255 chars).
    /// </summary>
    [StringLength(255)]
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the tool description.
    /// </summary>
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets the brand icon path.
    /// </summary>
    public string? Icon { get; set; }

    /// <summary>
    /// Gets or sets the icon URL (max 1000 chars).
    /// </summary>
    [StringLength(1000)]
    public string? IconUrl { get; set; }

    /// <summary>
    /// Gets or sets the authentication method of the tool.
    /// </summary>
    public ToolAuthenticationTypeEnum? AuthenticationType { get; set; }

    /// <summary>
    /// Gets or sets the vault credential type the tool needs.
    /// </summary>
    public string? CredentialType { get; set; }

    /// <summary>
    /// Gets or sets whether the tool supports a key-based connection.
    /// </summary>
    public bool SupportsApiKey { get; set; }

    /// <summary>
    /// Gets or sets whether the tool connects through the tenant's OAuth app.
    /// </summary>
    public bool SupportsOAuth { get; set; }

    /// <summary>
    /// Gets or sets whether the tenant has set up the OAuth app this tool needs.
    /// </summary>
    public bool TenantOAuthAppConfigured { get; set; }

    /// <summary>
    /// Gets or sets whether the tool is in the user's catalog.
    /// </summary>
    public bool IsAdded { get; set; }

    /// <summary>
    /// Gets or sets the attached credential identifier.
    /// </summary>
    public Guid? CredentialId { get; set; }

    /// <summary>
    /// Gets or sets the attached credential name.
    /// </summary>
    public string? CredentialName { get; set; }

    /// <summary>
    /// Gets or sets whether the attached credential belongs to the user alone.
    /// </summary>
    public bool IsPersonalCredential { get; set; }

    /// <summary>
    /// Gets or sets the current connection's authentication method
    /// (<c>oauth_2</c>, <c>api_key</c>, <c>bot_token</c> or <c>none</c>).
    /// </summary>
    public string? AuthMethod { get; set; }

    /// <summary>
    /// Gets or sets the simple fields accepted for a personal key or custom-tool connection.
    /// </summary>
    public List<ConnectorCredentialFieldDto> CredentialFields { get; set; } = [];

    /// <summary>
    /// Gets or sets the server-confirmed connection state.
    /// </summary>
    public string ConnectionState { get; set; } = "Unsupported";

    /// <summary>
    /// Gets or sets the typed connection or cleanup error code.
    /// </summary>
    [MaxLength(64)]
    public string? ConnectionErrorCode { get; set; }

    /// <summary>
    /// Gets or sets the actions the connector is allowed to run.
    /// </summary>
    public List<ConnectorActionDto> Actions { get; set; } = [];
}
