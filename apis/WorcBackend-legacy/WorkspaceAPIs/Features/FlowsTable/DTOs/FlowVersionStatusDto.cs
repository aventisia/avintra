namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents one version's number and derived status in an agent list summary.
/// </summary>
public class FlowVersionStatusDto
{
    /// <summary>
    /// Gets or sets the version number of the flow version.
    /// </summary>
    public int VersionNumber { get; set; }

    /// <summary>
    /// Gets or sets the derived status of the flow version.
    /// </summary>
    public FlowVersionStatusEnum Status { get; set; }
}
