namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Reports the server-owned state of a personal connector connection.
/// </summary>
public class ConnectorConnectionDto
{
    /// <summary>
    /// Gets or sets the user's connector catalog entry identifier.
    /// </summary>
    public Guid UserToolId { get; set; }

    /// <summary>
    /// Gets or sets the current connection state.
    /// </summary>
    public required string State { get; set; }

    /// <summary>
    /// Gets or sets the OAuth consent URL when consent is required.
    /// </summary>
    public string? ConnectUrl { get; set; }

    /// <summary>
    /// Gets or sets a secret-free typed failure code.
    /// </summary>
    public string? ErrorCode { get; set; }
}
