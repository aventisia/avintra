namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents a conversation along with its associated messages, including sender roles, content, metadata, and lifecycle information.
/// </summary>
public class AdminConversationMessageDto : AdminConversationDto
{
    /// <summary>
    /// Gets or sets the voice recording redaction status: not_required, processing, redacted, failed, or null.
    /// </summary>
    public string? RecordingStatus { get; set; }

    /// <summary>
    /// Gets or sets the aggregated transcript redaction audit.
    /// </summary>
    public RedactionAuditDto? RedactionAudit { get; set; }

    /// <summary>
    /// Gets or sets the collection of messages that belong to the conversation.
    /// </summary>
    public IEnumerable<ConversationMessageDto>? Messages { get; set; }

    /// <summary>
    /// Gets or sets the voice-history session envelope for test or legacy voice rows.
    /// </summary>
    public WorkspaceAPIs.Features.VoiceSessions.DTOs.VoiceHistorySessionDto? VoiceHistory { get; set; }
}
