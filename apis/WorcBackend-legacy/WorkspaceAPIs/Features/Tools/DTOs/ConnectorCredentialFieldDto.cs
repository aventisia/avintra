namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents one field required to connect a personal connector.
/// </summary>
public class ConnectorCredentialFieldDto
{
    /// <summary>
    /// Gets or sets the field name submitted in the connect payload.
    /// </summary>
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the human-readable field label.
    /// </summary>
    public required string Label { get; set; }

    /// <summary>
    /// Gets or sets the input type: <c>text</c>, <c>password</c> or <c>textarea</c>.
    /// </summary>
    public string Type { get; set; } = "text";

    /// <summary>
    /// Gets or sets whether the field must have a non-empty value.
    /// </summary>
    public bool Required { get; set; } = true;

    /// <summary>
    /// Gets or sets the optional field hint.
    /// </summary>
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets the optional starting value.
    /// </summary>
    public string? DefaultValue { get; set; }
}
