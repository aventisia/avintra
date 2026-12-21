namespace WorkspaceAPIs.DTOs;

/// <summary>
/// An update to the workspace's code audit retention period.
/// </summary>
public class CodeAuditRetentionUpdateDto
{
    /// <summary>
    /// Gets or sets how many days code audit entries are kept, from 1 to 3650.
    /// </summary>
    public int RetentionDays { get; set; }
}
