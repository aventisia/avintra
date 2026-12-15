namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A connector resolved for one Home chat turn, with the credential the call must use.
/// </summary>
public class ResolvedConnectorTool
{
    /// <summary>
    /// Gets or sets the catalog entry identifier.
    /// </summary>
    public Guid UserToolId { get; set; }

    /// <summary>
    /// Gets or sets the platform or custom tool identifier.
    /// </summary>
    public Guid ToolId { get; set; }

    /// <summary>
    /// Gets or sets whether the tool is a library tool or a custom tool.
    /// </summary>
    public ComponentTypeEnum Type { get; set; }

    /// <summary>
    /// Gets or sets the tool name.
    /// </summary>
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the tool source marker the pipeline expects.
    /// </summary>
    public required string Source { get; set; }

    /// <summary>
    /// Gets or sets the credential identifier the call must use; null when the tool needs no credential.
    /// </summary>
    public Guid? CredentialId { get; set; }

    /// <summary>
    /// Gets or sets the credential name; null when the tool needs no credential.
    /// </summary>
    public string? CredentialName { get; set; }

    /// <summary>
    /// Gets or sets the vault credential type the tool accepts; null when it needs no credential.
    /// </summary>
    public string? CredentialType { get; set; }

    /// <summary>
    /// Gets or sets whether the credential belongs to the caller alone.
    /// </summary>
    public bool IsPersonalCredential { get; set; }

    /// <summary>
    /// Gets or sets whether the caller picked the tool with <c>@</c> in this turn.
    /// </summary>
    public bool IsMentioned { get; set; }

    /// <summary>
    /// Gets or sets the approved actions.
    /// </summary>
    public List<ConnectorActionDto> Actions { get; set; } = [];
}
