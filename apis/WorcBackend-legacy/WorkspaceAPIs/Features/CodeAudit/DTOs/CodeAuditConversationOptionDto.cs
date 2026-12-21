namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A conversation that has code audit entries, for the conversation filter.
/// </summary>
public class CodeAuditConversationOptionDto
{
    /// <summary>
    /// Gets or sets the conversation identifier.
    /// </summary>
    public Guid ConversationId { get; set; }

    /// <summary>
    /// Gets or sets the conversation title (max length 200).
    /// </summary>
    [StringLength(200)]
    public string? Title { get; set; }
}
