namespace WorkspaceAPIs.DTOs;

/// <summary>
/// The reference of a stored code audit entry.
/// </summary>
public class CodeAuditEntryCreatedDto
{
    /// <summary>
    /// Gets or sets the unique identifier of the entry.
    /// </summary>
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets when the run happened, in UTC.
    /// </summary>
    public DateTimeOffset Timestamp { get; set; }
}
