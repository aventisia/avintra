namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Identifies the tool a user adds to their connector catalog.
/// </summary>
public class AddConnectorDto
{
    /// <summary>
    /// Gets or sets the library tool identifier.
    /// </summary>
    public Guid? PlatformToolId { get; set; }

    /// <summary>
    /// Gets or sets the custom tool identifier.
    /// </summary>
    public Guid? ToolId { get; set; }
}
