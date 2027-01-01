namespace WorkspaceAPIs.Features.VoiceSessions.DTOs;

/// <summary>
/// Safe, resolved settings for one VoiceAgent session.
/// </summary>
public sealed class VoiceAgentSettingsDto
{
    /// <summary>The flow version that owns the settings.</summary>
    [JsonPropertyName("flowVersionId")]
    public Guid FlowVersionId { get; init; }

    /// <summary>The parent flow identifier.</summary>
    [JsonPropertyName("flowId")]
    public Guid FlowId { get; init; }

    /// <summary>The human-readable agent name.</summary>
    [JsonPropertyName("agentName")]
    public string AgentName { get; init; } = string.Empty;

    /// <summary>The configured engine mode.</summary>
    [JsonPropertyName("engineMode")]
    public string EngineMode { get; init; } = "pipeline";

    /// <summary>Whether the pipeline starts preparing a reply before the caller finishes.</summary>
    [JsonPropertyName("preemptiveGeneration")]
    public bool PreemptiveGeneration { get; init; }

    /// <summary>Whether call recording is enabled for this agent.</summary>
    [JsonPropertyName("callRecording")]
    public bool CallRecording { get; init; }

    /// <summary>Whether the caller must consent before the call is recorded.</summary>
    [JsonPropertyName("callRecordingConsentRequired")]
    public bool CallRecordingConsentRequired { get; init; } = true;

    /// <summary>The tenant's private blob container that stores call recordings.</summary>
    [JsonPropertyName("tenantContainer")]
    public string TenantContainer { get; init; } = string.Empty;

    /// <summary>The resolved noise-cancellation mode: none, auto, or standard.</summary>
    [JsonPropertyName("noiseCancellation")]
    public string NoiseCancellation { get; init; } = "none";

    /// <summary>The normalized speaker that starts the conversation.</summary>
    [JsonPropertyName("firstSpeaker")]
    public string FirstSpeaker { get; init; } = "human";

    /// <summary>The resolved introduction for an AI-first session.</summary>
    [JsonPropertyName("introduction")]
    public string? Introduction { get; init; }

    /// <summary>The resolved language-model configuration.</summary>
    [JsonPropertyName("llm")]
    public VoiceModelSettingsDto Llm { get; init; } = new();

    /// <summary>The resolved speech-to-text configuration.</summary>
    [JsonPropertyName("stt")]
    public VoiceModelSettingsDto Stt { get; init; } = new();

    /// <summary>The resolved text-to-speech model configuration.</summary>
    [JsonPropertyName("tts")]
    public VoiceModelSettingsDto Tts { get; init; } = new();

    /// <summary>The resolved realtime model configuration.</summary>
    [JsonPropertyName("realtime")]
    public VoiceModelSettingsDto Realtime { get; init; } = new();

    /// <summary>The resolved pipeline text-to-speech voice settings.</summary>
    [JsonPropertyName("ttsVoice")]
    public VoiceOutputSettingsDto TtsVoice { get; init; } = new();

    /// <summary>The resolved persona and system prompt.</summary>
    [JsonPropertyName("persona")]
    public VoicePersonaSettingsDto Persona { get; init; } = new();

    /// <summary>The fixed spoken-style guidance included in the system prompt.</summary>
    [JsonPropertyName("spokenStyleGuidance")]
    public string SpokenStyleGuidance { get; init; } = string.Empty;

    /// <summary>The configured tools and their allowed actions.</summary>
    [JsonPropertyName("tools")]
    public List<VoiceToolSettingsDto> Tools { get; init; } = [];

    /// <summary>The knowledge-base retrieval settings.</summary>
    [JsonPropertyName("knowledgeBase")]
    public VoiceKnowledgeBaseSettingsDto KnowledgeBase { get; init; } = new();

    /// <summary>The configured skill names.</summary>
    [JsonPropertyName("skills")]
    public List<string> Skills { get; init; } = [];

    /// <summary>The configured memory settings.</summary>
    [JsonPropertyName("memory")]
    public VoiceMemorySettingsDto Memory { get; init; } = new();

    /// <summary>The variable defaults used for template substitution.</summary>
    [JsonPropertyName("variables")]
    public Dictionary<string, string> Variables { get; init; } = new(StringComparer.Ordinal);

    /// <summary>The pronunciation aliases applied to spoken output.</summary>
    [JsonPropertyName("pronunciations")]
    public List<VoicePronunciationSettingsDto> Pronunciations { get; init; } = [];

    /// <summary>The optional sound-effects settings.</summary>
    [JsonPropertyName("soundEffects")]
    public VoiceSoundEffectsSettingsDto? SoundEffects { get; init; }

    /// <summary>The resolved manager chain, nearest manager first.</summary>
    [JsonPropertyName("managerChain")]
    public List<VoiceManagerAgentSettingsDto> ManagerChain { get; init; } = [];

    /// <summary>The escalation rules and spoken fallback, already migrated and resolved.</summary>
    [JsonPropertyName("escalation")]
    public VoiceEscalationSettingsDto Escalation { get; init; } = new();

    /// <summary>The personal-data policy applied to voice transcripts and webhook payloads.</summary>
    [JsonPropertyName("redaction")]
    public VoiceRedactionSettings Redaction { get; init; } = new();

    /// <summary>What the AI reports about the call after it ends.</summary>
    [JsonPropertyName("analysis")]
    public VoiceAnalysisSettingsDto Analysis { get; init; } = new();
}

/// <summary>What the AI reports about a finished call, and the model that reads the transcript.</summary>
public sealed class VoiceAnalysisSettingsDto
{
    /// <summary>Whether finished calls are analyzed.</summary>
    [JsonPropertyName("enabled")]
    public bool Enabled { get; init; }

    /// <summary>The model provider name.</summary>
    [JsonPropertyName("provider")]
    public string? Provider { get; init; }

    /// <summary>The model name.</summary>
    [JsonPropertyName("model")]
    public string? Model { get; init; }

    /// <summary>The credential reference name; empty uses platform credentials.</summary>
    [JsonPropertyName("credentialName")]
    public string? CredentialName { get; init; }

    /// <summary>The selected standard results.</summary>
    [JsonPropertyName("results")]
    public List<string> Results { get; init; } = [];

    /// <summary>The statements each call is judged against.</summary>
    [JsonPropertyName("criteria")]
    public List<VoiceAnalysisCriterionDto> Criteria { get; init; } = [];

    /// <summary>The values to pick out of each call.</summary>
    [JsonPropertyName("fields")]
    public List<VoiceAnalysisFieldDto> Fields { get; init; } = [];
}

/// <summary>One statement a call is judged against.</summary>
public sealed class VoiceAnalysisCriterionDto
{
    /// <summary>The statement, such as "The caller's order was found".</summary>
    [JsonPropertyName("statement")]
    public string Statement { get; init; } = string.Empty;
}

/// <summary>One value to pick out of a call.</summary>
public sealed class VoiceAnalysisFieldDto
{
    /// <summary>The name shown with the value.</summary>
    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    /// <summary>The value type: text, number, boolean, or list.</summary>
    [JsonPropertyName("type")]
    public string Type { get; init; } = string.Empty;

    /// <summary>What to look for in the call.</summary>
    [JsonPropertyName("description")]
    public string Description { get; init; } = string.Empty;

    /// <summary>The allowed values of a list field.</summary>
    [JsonPropertyName("options")]
    public List<string> Options { get; init; } = [];
}

/// <summary>The identity of the agent that produced one voice response.</summary>
public sealed class VoiceAgentIdentityDto
{
    /// <summary>The agent's stable flow identifier.</summary>
    [JsonPropertyName("id")]
    public Guid Id { get; init; }

    /// <summary>The human-readable agent name.</summary>
    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    /// <summary>The published flow version that owns the agent settings.</summary>
    [JsonPropertyName("versionId")]
    public Guid VersionId { get; init; }

    /// <summary>The agent role: primary or manager.</summary>
    [JsonPropertyName("role")]
    public string Role { get; init; } = "primary";

    /// <summary>The delegation depth: 0 for the primary, 1 to 10 for a manager.</summary>
    [JsonPropertyName("depth")]
    public int Depth { get; init; }
}

/// <summary>One published manager agent in the delegation chain.</summary>
public sealed class VoiceManagerAgentSettingsDto
{
    /// <summary>The published flow version that owns the manager settings.</summary>
    [JsonPropertyName("flowVersionId")]
    public Guid FlowVersionId { get; init; }

    /// <summary>The manager's parent flow identifier.</summary>
    [JsonPropertyName("flowId")]
    public Guid FlowId { get; init; }

    /// <summary>The human-readable manager agent name.</summary>
    [JsonPropertyName("agentName")]
    public string AgentName { get; init; } = string.Empty;

    /// <summary>The manager's engine mode, or null when it answers with the primary's engine.</summary>
    [JsonPropertyName("engineMode")]
    public string? EngineMode { get; init; }

    /// <summary>The manager's language-model configuration, or null when it answers with the primary's.</summary>
    [JsonPropertyName("llm")]
    public VoiceModelSettingsDto? Llm { get; init; }

    /// <summary>The manager's speech-to-text configuration, or null when it answers with the primary's.</summary>
    [JsonPropertyName("stt")]
    public VoiceModelSettingsDto? Stt { get; init; }

    /// <summary>The manager's text-to-speech configuration, or null when it answers with the primary's.</summary>
    [JsonPropertyName("tts")]
    public VoiceModelSettingsDto? Tts { get; init; }

    /// <summary>The manager's realtime configuration, or null when it answers with the primary's.</summary>
    [JsonPropertyName("realtime")]
    public VoiceModelSettingsDto? Realtime { get; init; }

    /// <summary>The manager's pipeline voice settings, or null when it answers with the primary's.</summary>
    [JsonPropertyName("ttsVoice")]
    public VoiceOutputSettingsDto? TtsVoice { get; init; }

    /// <summary>The resolved manager persona and system prompt.</summary>
    [JsonPropertyName("persona")]
    public VoicePersonaSettingsDto Persona { get; init; } = new();

    /// <summary>The fixed spoken-style guidance included in the manager prompt.</summary>
    [JsonPropertyName("spokenStyleGuidance")]
    public string SpokenStyleGuidance { get; init; } = string.Empty;

    /// <summary>The manager's configured tools and their allowed actions.</summary>
    [JsonPropertyName("tools")]
    public List<VoiceToolSettingsDto> Tools { get; init; } = [];

    /// <summary>The manager's knowledge-base retrieval settings.</summary>
    [JsonPropertyName("knowledgeBase")]
    public VoiceKnowledgeBaseSettingsDto KnowledgeBase { get; init; } = new();

    /// <summary>The manager's configured skill names.</summary>
    [JsonPropertyName("skills")]
    public List<string> Skills { get; init; } = [];

    /// <summary>The manager's memory settings.</summary>
    [JsonPropertyName("memory")]
    public VoiceMemorySettingsDto Memory { get; init; } = new();

    /// <summary>The manager's variable defaults.</summary>
    [JsonPropertyName("variables")]
    public Dictionary<string, string> Variables { get; init; } = new(StringComparer.Ordinal);

    /// <summary>The manager's pronunciation aliases.</summary>
    [JsonPropertyName("pronunciations")]
    public List<VoicePronunciationSettingsDto> Pronunciations { get; init; } = [];
}

/// <summary>The escalation configuration the worker sees, already migrated and resolved.</summary>
public sealed class VoiceEscalationSettingsDto
{
    /// <summary>Whether escalation is enabled.</summary>
    [JsonPropertyName("enabled")]
    public bool Enabled { get; init; }

    /// <summary>The rules in priority order.</summary>
    [JsonPropertyName("rules")]
    public List<VoiceEscalationRuleSettingsDto> Rules { get; init; } = [];

    /// <summary>The spoken fallback: reprompt, message, or end.</summary>
    [JsonPropertyName("fallback")]
    public string Fallback { get; init; } = "reprompt";

    /// <summary>The closing message used when the fallback is message.</summary>
    [JsonPropertyName("fallbackMessage")]
    public string? FallbackMessage { get; init; }

    /// <summary>The last fallback that creates a support case when every destination fails.</summary>
    [JsonPropertyName("lastFallback")]
    public VoiceLastFallbackSettingsDto LastFallback { get; init; } = new();
}

/// <summary>The optional last fallback that emails a support address.</summary>
public sealed class VoiceLastFallbackSettingsDto
{
    /// <summary>Whether the last fallback is enabled.</summary>
    [JsonPropertyName("enabled")]
    public bool Enabled { get; init; }

    /// <summary>The support email address.</summary>
    [JsonPropertyName("email")]
    public string? Email { get; init; }
}

/// <summary>One escalation rule with its resolved destination.</summary>
public sealed class VoiceEscalationRuleSettingsDto
{
    /// <summary>The stable rule identifier.</summary>
    [JsonPropertyName("id")]
    public string Id { get; init; } = string.Empty;

    /// <summary>The destination type: phone or sip.</summary>
    [JsonPropertyName("type")]
    public string Type { get; init; } = string.Empty;

    /// <summary>The rule label.</summary>
    [JsonPropertyName("label")]
    public string Label { get; init; } = string.Empty;

    /// <summary>The natural-language condition the model matches.</summary>
    [JsonPropertyName("condition")]
    public string Condition { get; init; } = string.Empty;

    /// <summary>The phone destination when the rule type is phone.</summary>
    [JsonPropertyName("phone")]
    public VoicePhoneDestinationSettingsDto? Phone { get; init; }

    /// <summary>The SIP destination when the rule type is sip.</summary>
    [JsonPropertyName("sip")]
    public VoiceSipDestinationSettingsDto? Sip { get; init; }

    /// <summary>The optional fallback destination, tried once when the primary fails.</summary>
    [JsonPropertyName("fallbackDestination")]
    public VoiceEscalationDestinationSettingsDto? FallbackDestination { get; init; }
}

/// <summary>One fallback destination, flat and one level deep.</summary>
public sealed class VoiceEscalationDestinationSettingsDto
{
    /// <summary>The destination type: phone or sip.</summary>
    [JsonPropertyName("type")]
    public string Type { get; init; } = string.Empty;

    /// <summary>The phone values when the type is phone.</summary>
    [JsonPropertyName("phone")]
    public VoicePhoneDestinationSettingsDto? Phone { get; init; }

    /// <summary>The SIP values when the type is sip.</summary>
    [JsonPropertyName("sip")]
    public VoiceSipDestinationSettingsDto? Sip { get; init; }
}

/// <summary>A phone destination.</summary>
public sealed class VoicePhoneDestinationSettingsDto
{
    /// <summary>The destination number in E.164 format.</summary>
    [JsonPropertyName("number")]
    public string Number { get; init; } = string.Empty;
}

/// <summary>A resolved SIP destination.</summary>
public sealed class VoiceSipDestinationSettingsDto
{
    /// <summary>The SIP URI dialed by the worker.</summary>
    [JsonPropertyName("sipCallTo")]
    public string SipCallTo { get; init; } = string.Empty;

    /// <summary>The optional DTMF sequence sent after answer.</summary>
    [JsonPropertyName("dtmf")]
    public string? Dtmf { get; init; }
}

/// <summary>Provider and model settings for one voice pipeline component.</summary>
public sealed class VoiceModelSettingsDto
{
    /// <summary>The provider name.</summary>
    [JsonPropertyName("provider")]
    public string? Provider { get; init; }

    /// <summary>The provider model name.</summary>
    [JsonPropertyName("model")]
    public string? Model { get; init; }

    /// <summary>The credential reference name, never the credential secret.</summary>
    [JsonPropertyName("credentialName")]
    public string? CredentialName { get; init; }

    /// <summary>The optional maximum output token count.</summary>
    [JsonPropertyName("maxOutputTokens")]
    public int? MaxOutputTokens { get; init; }

    /// <summary>The optional reasoning effort.</summary>
    [JsonPropertyName("reasoningEffort")]
    public string? ReasoningEffort { get; init; }
}

/// <summary>Speech output language, voice, and speed settings shared by both engines.</summary>
public sealed class VoiceOutputSettingsDto
{
    /// <summary>The BCP-47 or provider language value.</summary>
    [JsonPropertyName("language")]
    public string? Language { get; init; }

    /// <summary>The provider voice name.</summary>
    [JsonPropertyName("voice")]
    public string? Voice { get; init; }

    /// <summary>The speech speed multiplier.</summary>
    [JsonPropertyName("speed")]
    public double Speed { get; init; } = 1;
}

/// <summary>Resolved VoiceAgent persona content.</summary>
public sealed class VoicePersonaSettingsDto
{
    /// <summary>The resolved goal.</summary>
    [JsonPropertyName("goal")]
    public string? Goal { get; init; }

    /// <summary>The resolved role.</summary>
    [JsonPropertyName("role")]
    public string? Role { get; init; }

    /// <summary>The resolved instructions.</summary>
    [JsonPropertyName("instructions")]
    public string? Instructions { get; init; }

    /// <summary>The composed system prompt.</summary>
    [JsonPropertyName("systemPrompt")]
    public string SystemPrompt { get; init; } = string.Empty;
}

/// <summary>One configured tool and its action approval modes.</summary>
public sealed class VoiceToolSettingsDto
{
    /// <summary>The tool name.</summary>
    [JsonPropertyName("tool")]
    public string? Tool { get; init; }

    /// <summary>The credential reference name.</summary>
    [JsonPropertyName("credentialName")]
    public string? CredentialName { get; init; }

    /// <summary>The permitted actions.</summary>
    [JsonPropertyName("actions")]
    public List<VoiceToolActionSettingsDto> Actions { get; init; } = [];

    /// <summary>The mailbox or site addresses a Microsoft 365 tool may act on.</summary>
    [JsonPropertyName("addresses")]
    public List<string> Addresses { get; init; } = [];
}

/// <summary>One tool action and its approval mode.</summary>
public sealed class VoiceToolActionSettingsDto
{
    /// <summary>The action name.</summary>
    [JsonPropertyName("action")]
    public string? Action { get; init; }

    /// <summary>The configured approval mode.</summary>
    [JsonPropertyName("approval")]
    public string Approval { get; init; } = "auto";
}

/// <summary>Knowledge-base retrieval settings.</summary>
public sealed class VoiceKnowledgeBaseSettingsDto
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

/// <summary>VoiceAgent memory settings.</summary>
public sealed class VoiceMemorySettingsDto
{
    /// <summary>The configured memory provider; voice calls ignore it and keep only short-term turns.</summary>
    [JsonPropertyName("provider")]
    public string? Provider { get; init; }

    /// <summary>The maximum number of short-term turns.</summary>
    [JsonPropertyName("maxShortTermTurns")]
    public int? MaxShortTermTurns { get; init; }
}

/// <summary>One pronunciation replacement.</summary>
public sealed class VoicePronunciationSettingsDto
{
    /// <summary>The written term.</summary>
    [JsonPropertyName("term")]
    public string Term { get; init; } = string.Empty;

    /// <summary>The spoken pronunciation.</summary>
    [JsonPropertyName("pronunciation")]
    public string Pronunciation { get; init; } = string.Empty;
}

/// <summary>Voice sound-effects passthrough settings.</summary>
public sealed class VoiceSoundEffectsSettingsDto
{
    /// <summary>Whether sound effects are enabled.</summary>
    [JsonPropertyName("enabled")]
    public bool Enabled { get; init; }

    /// <summary>The optional tool-call cue URL.</summary>
    [JsonPropertyName("toolCallCueUrl")]
    public string? ToolCallCueUrl { get; init; }

    /// <summary>The optional ambience URL.</summary>
    [JsonPropertyName("ambienceUrl")]
    public string? AmbienceUrl { get; init; }
}
