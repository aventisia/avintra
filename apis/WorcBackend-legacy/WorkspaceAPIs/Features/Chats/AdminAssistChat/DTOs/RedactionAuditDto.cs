namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Aggregated transcript redaction counts for one conversation.
/// </summary>
public sealed class RedactionAuditDto
{
    /// <summary>Gets or sets the redaction count per lowercase category name.</summary>
    public Dictionary<string, int> Categories { get; set; } = [];

    /// <summary>Gets or sets the total number of redactions.</summary>
    public int Total { get; set; }
}
