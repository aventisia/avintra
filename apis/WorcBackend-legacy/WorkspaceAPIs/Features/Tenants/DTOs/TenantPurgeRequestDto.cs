namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Identifies the tenant whose Workspace data is purged.
/// </summary>
public class TenantPurgeRequestDto
{
    /// <summary>
    /// Gets or sets the tenant identifier to purge.
    /// </summary>
    [RequiredGuid]
    public Guid TenantId { get; set; }
}
