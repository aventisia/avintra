namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Filters for the code audit trail: person, conversation, date range and outcome.
/// </summary>
public class CodeAuditFilterDto
{
    /// <summary>
    /// Gets or sets the user whose runs are listed.
    /// </summary>
    public Guid? UserId { get; set; }

    /// <summary>
    /// Gets or sets the conversation whose runs are listed.
    /// </summary>
    public Guid? ConversationId { get; set; }

    /// <summary>
    /// Gets or sets the earliest run time to include (UTC).
    /// </summary>
    public DateTimeOffset? From { get; set; }

    /// <summary>
    /// Gets or sets the latest run time to include (UTC).
    /// </summary>
    public DateTimeOffset? To { get; set; }

    /// <summary>
    /// Gets or sets the run outcome to include: success, error, timeout, oom or output_limit (max length 32).
    /// </summary>
    [StringLength(32)]
    public string? Outcome { get; set; }

    /// <summary>
    /// Gets or sets the 1-based page number.
    /// </summary>
    public int Page { get; set; } = 1;

    /// <summary>
    /// Gets or sets the page size, at most 100.
    /// </summary>
    public int PageSize { get; set; } = 25;
}
