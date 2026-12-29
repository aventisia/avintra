namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Starts a personal connection for one library or custom tool.
/// </summary>
public class ConnectConnectorDto
{
    /// <summary>
    /// Gets or sets the library tool identifier.
    /// </summary>
    public Guid? PlatformToolId { get; set; }

    /// <summary>
    /// Gets or sets the custom tool identifier.
    /// </summary>
    public Guid? ToolId { get; set; }

    /// <summary>
    /// Gets or sets the explicitly selected authentication method.
    /// </summary>
    [StringLength(32)]
    public required string Method { get; set; }

    /// <summary>
    /// Gets or sets key material for key-based connections.
    /// </summary>
    public object? Data { get; set; }
}
