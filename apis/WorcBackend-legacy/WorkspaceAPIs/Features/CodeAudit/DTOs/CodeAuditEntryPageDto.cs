namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A page of code audit trail entries.
/// </summary>
public class CodeAuditEntryPageDto
{
    /// <summary>
    /// Gets or sets the entries on this page, newest first.
    /// </summary>
    public List<CodeAuditEntryRowDto> Items { get; set; } = new();

    /// <summary>
    /// Gets or sets the total number of entries matching the filters.
    /// </summary>
    public int TotalCount { get; set; }

    /// <summary>
    /// Gets or sets the 1-based page number.
    /// </summary>
    public int Page { get; set; }

    /// <summary>
    /// Gets or sets the page size.
    /// </summary>
    public int PageSize { get; set; }
}
