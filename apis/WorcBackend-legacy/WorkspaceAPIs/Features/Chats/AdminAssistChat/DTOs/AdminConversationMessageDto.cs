namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents a conversation along with its associated messages, including sender roles, content, metadata, and lifecycle information.
/// </summary>
public class AdminConversationMessageDto : AdminConversationDto
{
    /// <summary>
    /// Gets or sets when the conversation started.
    /// </summary>
    public DateTimeOffset CreatedOn { get; set; }

    /// <summary>
    /// Gets or sets when the conversation last changed.
    /// </summary>
    public DateTimeOffset LastModifiedOn { get; set; }

    /// <summary>
    /// Gets or sets the public channel that started a voice conversation.
    /// </summary>
    public ConversationVoiceSourceEnum VoiceSource { get; set; }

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

    /// <summary>
    /// Gets or sets how a voice call ended, or null when it was not recorded.
    /// </summary>
    public WorkspaceAPIs.Features.VoiceSessions.DTOs.VoiceHistoryEndDto? VoiceEnd { get; set; }

    /// <summary>
    /// Gets or sets what the AI reported about a voice call, or null when it was not analyzed.
    /// </summary>
    public WorkspaceAPIs.Features.VoiceSessions.DTOs.VoiceHistoryAnalysisDto? VoiceAnalysis { get; set; }
}
