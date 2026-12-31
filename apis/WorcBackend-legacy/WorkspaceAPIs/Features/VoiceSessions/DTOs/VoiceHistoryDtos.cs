namespace WorkspaceAPIs.Features.VoiceSessions.DTOs;

/// <summary>
/// Sanitized, display-safe voice-history configuration snapshot.
/// </summary>
public sealed class VoiceHistoryConfigDto
{
    /// <summary>The config schema version.</summary>
    [JsonPropertyName("schemaVersion")]
    public int SchemaVersion { get; init; } = 1;

    /// <summary>The agent display name.</summary>
    [JsonPropertyName("agentName")]
    public string AgentName { get; init; } = string.Empty;

    /// <summary>The flow that owns the settings.</summary>
    [JsonPropertyName("flowId")]
    public Guid FlowId { get; init; }

    /// <summary>The flow version that owns the settings.</summary>
    [JsonPropertyName("flowVersionId")]
    public Guid FlowVersionId { get; init; }

    /// <summary>The configured engine mode.</summary>
    [JsonPropertyName("engineMode")]
    public string EngineMode { get; init; } = "pipeline";

    /// <summary>The normalized speaker that starts the conversation.</summary>
    [JsonPropertyName("firstSpeaker")]
    public string FirstSpeaker { get; init; } = "human";

    /// <summary>Whether an introduction is available.</summary>
    [JsonPropertyName("hasIntroduction")]
    public bool HasIntroduction { get; init; }

    /// <summary>Whether the pipeline starts preparing a reply before the caller finishes.</summary>
    [JsonPropertyName("preemptiveGeneration")]
    public bool PreemptiveGeneration { get; init; }

    /// <summary>Whether call recording is enabled for this agent.</summary>
    [JsonPropertyName("callRecording")]
    public bool CallRecording { get; init; }

    /// <summary>Whether the caller must consent before the call is recorded.</summary>
    [JsonPropertyName("callRecordingConsentRequired")]
    public bool CallRecordingConsentRequired { get; init; }

    /// <summary>The resolved noise-cancellation mode.</summary>
    [JsonPropertyName("noiseCancellation")]
    public string NoiseCancellation { get; init; } = "none";

    /// <summary>The resolved language-model configuration.</summary>
    [JsonPropertyName("llm")]
    public VoiceHistoryModelDto Llm { get; init; } = new();

    /// <summary>The resolved speech-to-text configuration.</summary>
    [JsonPropertyName("stt")]
    public VoiceHistoryModelDto Stt { get; init; } = new();

    /// <summary>The resolved text-to-speech model configuration.</summary>
    [JsonPropertyName("tts")]
    public VoiceHistoryModelDto Tts { get; init; } = new();

    /// <summary>The resolved realtime model configuration.</summary>
    [JsonPropertyName("realtime")]
    public VoiceHistoryModelDto Realtime { get; init; } = new();

    /// <summary>The resolved pipeline text-to-speech voice settings.</summary>
    [JsonPropertyName("ttsVoice")]
    public VoiceHistoryVoiceDto TtsVoice { get; init; } = new();

    /// <summary>The configured tools and their allowed actions.</summary>
    [JsonPropertyName("tools")]
    public List<VoiceHistoryToolDto> Tools { get; init; } = [];

    /// <summary>The knowledge-base retrieval settings.</summary>
    [JsonPropertyName("knowledgeBase")]
    public VoiceHistoryKnowledgeBaseDto KnowledgeBase { get; init; } = new();

    /// <summary>The configured skill names.</summary>
    [JsonPropertyName("skills")]
    public List<string> Skills { get; init; } = [];

    /// <summary>The maximum number of short-term turns.</summary>
    [JsonPropertyName("maxShortTermTurns")]
    public int? MaxShortTermTurns { get; init; }

    /// <summary>The resolved manager chain, nearest manager first.</summary>
    [JsonPropertyName("managerChain")]
    public List<VoiceHistoryManagerDto> ManagerChain { get; init; } = [];

    /// <summary>The escalation summary.</summary>
    [JsonPropertyName("escalation")]
    public VoiceHistoryEscalationDto Escalation { get; init; } = new();

    /// <summary>The personal-data policy summary.</summary>
    [JsonPropertyName("redaction")]
    public VoiceHistoryRedactionDto Redaction { get; init; } = new();

    /// <summary>Whether the call was set to be analyzed, or null when the call predates analysis.</summary>
    [JsonPropertyName("analysis")]
    public VoiceHistoryAnalysisConfigDto? Analysis { get; init; }
}

/// <summary>Whether finished calls are analyzed, and the model that reads them.</summary>
public sealed class VoiceHistoryAnalysisConfigDto
{
    /// <summary>Whether analysis is enabled.</summary>
    [JsonPropertyName("enabled")]
    public bool Enabled { get; init; }

    /// <summary>The model that reads the transcript.</summary>
    [JsonPropertyName("model")]
    public VoiceHistoryModelDto Model { get; init; } = new();
}

/// <summary>Safe model settings for voice history display.</summary>
public sealed class VoiceHistoryModelDto
{
    /// <summary>The provider name.</summary>
    [JsonPropertyName("provider")]
    public string? Provider { get; init; }

    /// <summary>The provider model name.</summary>
    [JsonPropertyName("model")]
    public string? Model { get; init; }

    /// <summary>The optional maximum output token count.</summary>
    [JsonPropertyName("maxOutputTokens")]
    public int? MaxOutputTokens { get; init; }

    /// <summary>The optional reasoning effort.</summary>
    [JsonPropertyName("reasoningEffort")]
    public string? ReasoningEffort { get; init; }
}

/// <summary>Speech output language, voice, and speed.</summary>
public sealed class VoiceHistoryVoiceDto
{
    /// <summary>The language value.</summary>
    [JsonPropertyName("language")]
    public string? Language { get; init; }

    /// <summary>The provider voice name.</summary>
    [JsonPropertyName("voice")]
    public string? Voice { get; init; }

    /// <summary>The speech speed multiplier.</summary>
    [JsonPropertyName("speed")]
    public double Speed { get; init; } = 1;
}

/// <summary>One configured tool, its action approvals and selected queues.</summary>
public sealed class VoiceHistoryToolDto
{
    /// <summary>The tool name.</summary>
    [JsonPropertyName("tool")]
    public string? Tool { get; init; }

    /// <summary>The permitted actions.</summary>
    [JsonPropertyName("actions")]
    public List<VoiceHistoryToolActionDto> Actions { get; init; } = [];

    /// <summary>The selected queue names for the built-in Queues tool.</summary>
    [JsonPropertyName("queues")]
    public List<string> Queues { get; init; } = [];
}

/// <summary>One tool action and its approval mode.</summary>
public sealed class VoiceHistoryToolActionDto
{
    /// <summary>The action name.</summary>
    [JsonPropertyName("action")]
    public string? Action { get; init; }

    /// <summary>The configured approval mode.</summary>
    [JsonPropertyName("approval")]
    public string Approval { get; init; } = "auto";
}

/// <summary>Knowledge-base retrieval settings.</summary>
public sealed class VoiceHistoryKnowledgeBaseDto
{
    /// <summary>The selected knowledge-base names.</summary>
    [JsonPropertyName("names")]
    public List<string> Names { get; init; } = [];

    /// <summary>The configured maximum chunk count.</summary>
    [JsonPropertyName("topK")]
    public int TopK { get; init; } = 5;

    /// <summary>The optional source similarity threshold.</summary>
    [JsonPropertyName("sourceThreshold")]
    public double? SourceThreshold { get; init; }
}

/// <summary>One manager agent summary.</summary>
public sealed class VoiceHistoryManagerDto
{
    /// <summary>The manager flow version.</summary>
    [JsonPropertyName("flowVersionId")]
    public Guid FlowVersionId { get; init; }

    /// <summary>The manager flow.</summary>
    [JsonPropertyName("flowId")]
    public Guid FlowId { get; init; }

    /// <summary>The manager agent name.</summary>
    [JsonPropertyName("agentName")]
    public string AgentName { get; init; } = string.Empty;

    /// <summary>The manager engine mode.</summary>
    [JsonPropertyName("engineMode")]
    public string? EngineMode { get; init; }

    /// <summary>The manager language-model configuration.</summary>
    [JsonPropertyName("llm")]
    public VoiceHistoryModelDto? Llm { get; init; }

    /// <summary>The manager pipeline voice settings.</summary>
    [JsonPropertyName("ttsVoice")]
    public VoiceHistoryVoiceDto? TtsVoice { get; init; }
}

/// <summary>Escalation summary without destinations.</summary>
public sealed class VoiceHistoryEscalationDto
{
    /// <summary>Whether escalation is enabled.</summary>
    [JsonPropertyName("enabled")]
    public bool Enabled { get; init; }

    /// <summary>The spoken fallback mode.</summary>
    [JsonPropertyName("fallback")]
    public string Fallback { get; init; } = "reprompt";

    /// <summary>Whether a fallback message is present.</summary>
    [JsonPropertyName("hasFallbackMessage")]
    public bool HasFallbackMessage { get; init; }

    /// <summary>The escalation rules summary.</summary>
    [JsonPropertyName("rules")]
    public List<VoiceHistoryEscalationRuleDto> Rules { get; init; } = [];
}

/// <summary>One escalation rule summary.</summary>
public sealed class VoiceHistoryEscalationRuleDto
{
    /// <summary>The stable rule identifier.</summary>
    [JsonPropertyName("id")]
    public string Id { get; init; } = string.Empty;

    /// <summary>The destination type.</summary>
    [JsonPropertyName("type")]
    public string Type { get; init; } = string.Empty;

    /// <summary>The rule label.</summary>
    [JsonPropertyName("label")]
    public string Label { get; init; } = string.Empty;
}

/// <summary>Redaction policy summary.</summary>
public sealed class VoiceHistoryRedactionDto
{
    /// <summary>Whether transcript redaction is enabled.</summary>
    [JsonPropertyName("enabled")]
    public bool Enabled { get; init; }

    /// <summary>The configured category names.</summary>
    [JsonPropertyName("categories")]
    public List<string> Categories { get; init; } = [];
}

/// <summary>Voice-history session envelope returned by history reads.</summary>
public sealed class VoiceHistorySessionDto
{
    /// <summary>The schema version.</summary>
    [JsonPropertyName("schemaVersion")]
    public int SchemaVersion { get; init; } = 1;

    /// <summary>Whether a carrier row was recorded.</summary>
    [JsonPropertyName("recorded")]
    public bool Recorded { get; init; }

    /// <summary>The recorded session mode.</summary>
    [JsonPropertyName("mode")]
    public string Mode { get; init; } = VoiceHistoryMetadata.ModeNotRecorded;

    /// <summary>The sanitized configuration snapshot.</summary>
    [JsonPropertyName("config")]
    public VoiceHistoryConfigDto? Config { get; init; }
}

/// <summary>How a voice call ended, recorded by the voice worker.</summary>
public sealed class VoiceHistoryEndDto
{
    /// <summary>The worker's close reason.</summary>
    [JsonPropertyName("reason")]
    public string? Reason { get; init; }

    /// <summary>When the call ended.</summary>
    [JsonPropertyName("endedAt")]
    public DateTimeOffset? EndedAt { get; init; }

    /// <summary>The token totals of the call's realtime replies.</summary>
    [JsonPropertyName("usage")]
    public VoiceHistoryUsageDto? Usage { get; init; }
}

/// <summary>Token totals of a call's realtime replies.</summary>
public sealed class VoiceHistoryUsageDto
{
    /// <summary>The input token count.</summary>
    [JsonPropertyName("inputTokens")]
    public long InputTokens { get; init; }

    /// <summary>The output token count.</summary>
    [JsonPropertyName("outputTokens")]
    public long OutputTokens { get; init; }

    /// <summary>Whether some replies reported no tokens.</summary>
    [JsonPropertyName("isPartial")]
    public bool IsPartial { get; init; }

    /// <summary>The realtime models that used the tokens.</summary>
    [JsonPropertyName("models")]
    public List<string> Models { get; init; } = [];
}

/// <summary>What the AI reported about a finished call; unselected results are null.</summary>
public sealed class VoiceHistoryAnalysisDto
{
    /// <summary>The status of an analysis that is still running.</summary>
    public const string Pending = "pending";

    /// <summary>The status of a call that could not be analyzed.</summary>
    public const string Failed = "failed";

    /// <summary>The status: pending, completed, or failed.</summary>
    [JsonPropertyName("status")]
    public string Status { get; init; } = string.Empty;

    /// <summary>Why the call was not analyzed: analysis_failed, no_conversation, or redaction_failed.</summary>
    [JsonPropertyName("reason")]
    public string? Reason { get; init; }

    /// <summary>When the analysis was requested.</summary>
    [JsonPropertyName("startedAt")]
    public DateTimeOffset StartedAt { get; init; }

    /// <summary>The call summary.</summary>
    [JsonPropertyName("summary")]
    public string? Summary { get; init; }

    /// <summary>Why the caller rang.</summary>
    [JsonPropertyName("intent")]
    public string? Intent { get; init; }

    /// <summary>The resolution: resolved, partly_resolved, not_resolved, or unclear.</summary>
    [JsonPropertyName("resolution")]
    public string? Resolution { get; init; }

    /// <summary>The satisfaction: satisfied, neutral, dissatisfied, or unclear.</summary>
    [JsonPropertyName("satisfaction")]
    public string? Satisfaction { get; init; }

    /// <summary>The reason for the satisfaction.</summary>
    [JsonPropertyName("satisfactionReason")]
    public string? SatisfactionReason { get; init; }

    /// <summary>What was promised or still has to be done.</summary>
    [JsonPropertyName("followUps")]
    public List<string>? FollowUps { get; init; }

    /// <summary>What the caller asked and the agent could not answer.</summary>
    [JsonPropertyName("unansweredQuestions")]
    public List<string>? UnansweredQuestions { get; init; }

    /// <summary>The success criteria with their verdicts.</summary>
    [JsonPropertyName("criteria")]
    public List<VoiceHistoryAnalysisCriterionDto> Criteria { get; init; } = [];

    /// <summary>The custom fields with their values.</summary>
    [JsonPropertyName("fields")]
    public List<VoiceHistoryAnalysisFieldDto> Fields { get; init; } = [];

    /// <summary>The model that read the transcript, or null when it was not recorded.</summary>
    [JsonPropertyName("model")]
    public string? Model { get; init; }

    /// <summary>The input tokens the analysis used.</summary>
    [JsonPropertyName("inputTokens")]
    public long InputTokens { get; init; }

    /// <summary>The output tokens the analysis used.</summary>
    [JsonPropertyName("outputTokens")]
    public long OutputTokens { get; init; }
}

/// <summary>One success criterion's verdict.</summary>
public sealed class VoiceHistoryAnalysisCriterionDto
{
    /// <summary>The statement the call was judged against.</summary>
    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    /// <summary>The verdict: met, not_met, or unclear.</summary>
    [JsonPropertyName("result")]
    public string Result { get; init; } = string.Empty;

    /// <summary>The reason for the verdict.</summary>
    [JsonPropertyName("reason")]
    public string? Reason { get; init; }
}

/// <summary>One custom field's value.</summary>
public sealed class VoiceHistoryAnalysisFieldDto
{
    /// <summary>The field name.</summary>
    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    /// <summary>The display value, or null when the call does not mention it.</summary>
    [JsonPropertyName("value")]
    public string? Value { get; init; }
}

/// <summary>Voice conversation history for Studio detail.</summary>
public sealed class VoiceConversationHistoryDto
{
    /// <summary>The conversation summary.</summary>
    [JsonPropertyName("conversation")]
    public VoiceConversationHistoryConversationDto Conversation { get; init; } = new();

    /// <summary>The voice-history session envelope.</summary>
    [JsonPropertyName("session")]
    public VoiceHistorySessionDto? Session { get; init; }

    /// <summary>How the call ended, or null when it was not recorded.</summary>
    [JsonPropertyName("end")]
    public VoiceHistoryEndDto? End { get; init; }

    /// <summary>What the AI reported about the call, or null when it was not analyzed.</summary>
    [JsonPropertyName("analysis")]
    public VoiceHistoryAnalysisDto? Analysis { get; init; }

    /// <summary>The visible messages in chronological order.</summary>
    [JsonPropertyName("messages")]
    public List<ConversationMessageDto> Messages { get; init; } = [];
}

/// <summary>Conversation identity for history reads.</summary>
public sealed class VoiceConversationHistoryConversationDto
{
    /// <summary>The conversation identifier.</summary>
    [JsonPropertyName("id")]
    public Guid Id { get; init; }

    /// <summary>The flow version identifier.</summary>
    [JsonPropertyName("flowVersionId")]
    public Guid? FlowVersionId { get; init; }

    /// <summary>The channel that created the conversation.</summary>
    [JsonPropertyName("channel")]
    public string Channel { get; init; } = "Voice";

    /// <summary>The voice source.</summary>
    [JsonPropertyName("voiceSource")]
    public string VoiceSource { get; init; } = "Studio";

    /// <summary>The conversation status.</summary>
    [JsonPropertyName("status")]
    public string Status { get; init; } = string.Empty;

    /// <summary>The creation timestamp.</summary>
    [JsonPropertyName("createdOn")]
    public DateTimeOffset CreatedOn { get; init; }

    /// <summary>The last modification timestamp.</summary>
    [JsonPropertyName("lastModifiedOn")]
    public DateTimeOffset LastModifiedOn { get; init; }

    /// <summary>The owning user identifier.</summary>
    [JsonPropertyName("userId")]
    public Guid UserId { get; init; }
}
