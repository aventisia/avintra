namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents one action a connector can run, with its approval mode.
/// </summary>
public class ConnectorActionDto
{
    /// <summary>
    /// Gets or sets the operation identifier.
    /// </summary>
    public required string Action { get; set; }

    /// <summary>
    /// Gets or sets the approval mode: <c>auto</c>, <c>human</c> or <c>blocked</c>.
    /// </summary>
    public string Approval { get; set; } = "human";

    /// <summary>
    /// Gets or sets the HTTP method of the operation.
    /// </summary>
    public string? Method { get; set; }

    /// <summary>
    /// Gets or sets the operation summary.
    /// </summary>
    public string? Summary { get; set; }

    /// <summary>
    /// Gets or sets whether the operation only reads data.
    /// </summary>
    public bool IsReadOnly { get; set; }
}
