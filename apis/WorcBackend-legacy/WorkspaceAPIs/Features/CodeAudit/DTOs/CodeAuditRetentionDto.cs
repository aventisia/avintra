namespace WorkspaceAPIs.DTOs;

/// <summary>
/// The workspace's code audit retention period in days.
/// </summary>
public class CodeAuditRetentionDto
{
    /// <summary>
    /// Gets or sets how many days code audit entries are kept.
    /// </summary>
    public int RetentionDays { get; set; }
}
