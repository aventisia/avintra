namespace WorkspaceAPIs.DTOs;

public class AssistChatDto
{
    /// <summary>
    /// Gets or sets the unique identifier of the associated flow version.
    /// </summary>
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets the name of the flow.
    /// </summary>
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the description of the block pr template.
    /// </summary>
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether the flow version is archived.
    /// </summary>
    public bool IsArchived { get; set; }

    /// <summary>
    /// Gets or sets the version number of the flow version.
    /// </summary>
    public int VersionNumber { get; set; }

    /// <summary>
    /// Gets or sets the type of the parent flow.
    /// </summary>
    public FlowTypesEnum FlowType { get; set; }

    /// <summary>
    /// Gets or sets the list of default actions available for the chat agent.
    /// </summary>
    public List<string> DefaultActions { get; set; } = [];

    /// <summary>
    /// Gets or sets who speaks first in a VoiceAgent conversation (<c>human</c> or <c>ai</c>).
    /// </summary>
    public string FirstSpeaker { get; set; } = "human";

    /// <summary>
    /// Gets or sets the VoiceAgent introduction played once per conversation.
    /// </summary>
    public string VoiceIntroduction { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the model a VoiceAgent uses to answer the caller, empty when none is configured.
    /// </summary>
    public string LanguageModel { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets a value indicating whether the VoiceAgent records its calls.
    /// </summary>
    public bool CallRecording { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether the caller must consent before a call is recorded.
    /// </summary>
    public bool CallRecordingConsentRequired { get; set; } = true;

    /// <summary>
    /// Gets or sets the timestamp of the conversation (e.g., last activity time).
    /// </summary>
    public DateTimeOffset Timestamp { get; set; }

    /// <summary>
    /// Gets or sets the list of conversations (ordered by most recent first).
    /// </summary>
    public List<ConversationSummaryDto> Conversations { get; set; } = new();

    /// <summary>
    /// Gets or sets the username of the modified.
    /// </summary>
    public string? LastModifiedByUsername { get; set; }

    /// <summary>
    /// Gets or sets the username of the user who last modified the record.
    /// This property is intended for response purposes only.
    /// </summary>
    public string? LastModifiedBy { get; set; }

    /// <summary>
    /// Gets or sets the date and time when the record was last modified.
    /// This property is intended for response purposes only.
    /// </summary>
    public DateTimeOffset? LastModifiedOn { get; set; }
}