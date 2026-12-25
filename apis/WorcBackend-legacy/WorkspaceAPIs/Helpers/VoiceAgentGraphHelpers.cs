using ExecutorLibrary.Helpers;
using ExecutorLibrary.Models;
using WorkspaceAPIs.Features.VoiceTelephony;

namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Single-node VoiceAgent graph rules shared by publish validation and template normalization,
/// mirroring the studio <c>voice-agent-graph.util.ts</c> contract. The only executable node
/// allowed is the Voice AI node (<c>aiNode</c> named <c>CreateVoiceAIAgent</c>);
/// the <c>modelNode</c> support node may remain.
/// </summary>
public static class VoiceAgentGraphHelpers
{
    /// <summary>
    /// Name identifying the Voice AI action node.
    /// </summary>
    public const string VoiceAgentNodeName = "CreateVoiceAIAgent";

    /// <summary>
    /// Input key holding the who-speaks-first choice.
    /// </summary>
    public const string FirstSpeakerKey = "__FirstSpeaker__Voice";

    /// <summary>
    /// Input key holding the AI introduction.
    /// </summary>
    public const string IntroductionKey = "__Introduction__Voice";

    /// <summary>
    /// Input key holding the optional manager agent reference.
    /// </summary>
    public const string ManagerAgentKey = "__ManagerAgent__Voice";

    /// <summary>
    /// Input key holding the ordered manager agent references.
    /// </summary>
    public const string ManagerAgentsKey = "__ManagerAgents__Voice";

    /// <summary>
    /// Input key holding the persona goal.
    /// </summary>
    public const string GoalKey = "__Goal__Voice";

    /// <summary>
    /// Input key holding the persona role.
    /// </summary>
    public const string RoleKey = "__Role__Voice";

    /// <summary>
    /// Input key holding the persona instructions.
    /// </summary>
    public const string InstructionsKey = "__Instructions__Voice";

    /// <summary>
    /// Input key holding the engine mode (realtime or pipeline).
    /// </summary>
    public const string EngineModeKey = "__EngineMode__Voice";

    /// <summary>
    /// Input key holding the realtime model configuration.
    /// </summary>
    public const string RealtimeVoiceKey = "__ModelConfig__RealtimeVoice";

    /// <summary>
    /// Input key holding the preemptive generation flag.
    /// </summary>
    public const string PreemptiveGenerationKey = "__PreemptiveGeneration__Voice";

    /// <summary>
    /// Input key holding the call-recording flag.
    /// </summary>
    public const string CallRecordingKey = "__CallRecording__Voice";

    /// <summary>
    /// Input key holding whether the caller must consent before a call is recorded.
    /// </summary>
    public const string CallRecordingConsentRequiredKey = "__CallRecordingConsentRequired__Voice";

    /// <summary>
    /// Input key holding the noise-cancellation mode.
    /// </summary>
    public const string NoiseCancellationKey = "__NoiseCancellation__Voice";

    /// <summary>
    /// Input key holding the pipeline language model configuration.
    /// </summary>
    public const string PipelineLlmKey = "__ModelConfig__Voice";

    /// <summary>
    /// Input key holding the pipeline speech-to-text configuration.
    /// </summary>
    public const string PipelineSpeechToTextKey = "__ModelConfig__SpeechToText";

    /// <summary>
    /// Input key holding the pipeline text-to-speech configuration.
    /// </summary>
    public const string PipelineTextToSpeechKey = "__ModelConfig__TextToSpeech";

    /// <summary>
    /// Input key holding the pipeline text-to-speech voice settings.
    /// </summary>
    public const string PipelineVoiceKey = "__VoiceConfig__TextToSpeech";

    /// <summary>
    /// Input key holding the tool configuration list.
    /// </summary>
    public const string ToolsConfigKey = "__ToolsConfig__Voice";

    /// <summary>
    /// Input key holding the knowledge-base configuration.
    /// </summary>
    public const string KnowledgeBaseConfigKey = "__KbConfig__Voice";

    /// <summary>
    /// Input key holding the skill configuration.
    /// </summary>
    public const string SkillsConfigKey = "__SkillsConfig__Voice";

    /// <summary>
    /// Input key holding the memory configuration.
    /// </summary>
    public const string MemoryConfigKey = "__MemoryConfig__Voice";

    /// <summary>
    /// Input key holding the dynamic variable defaults.
    /// </summary>
    public const string VariablesKey = "__Variables__Voice";

    /// <summary>
    /// Input key holding the pronunciation alias list.
    /// </summary>
    public const string PronunciationKey = "__Pronunciation__Voice";

    /// <summary>
    /// Input key holding the escalation destination.
    /// </summary>
    public const string EscalationDestinationKey = "__EscalationDestination__Voice";

    /// <summary>
    /// Input key holding the escalation condition.
    /// </summary>
    public const string EscalationConditionKey = "__EscalationCondition__Voice";

    /// <summary>
    /// Input key holding the escalation fallback choice.
    /// </summary>
    public const string EscalationFallbackKey = "__EscalationFallback__Voice";

    /// <summary>
    /// Input key holding the escalation rules array in priority order.
    /// </summary>
    public const string EscalationRulesKey = "__EscalationRules__Voice";

    /// <summary>
    /// Input key holding the message spoken when the escalation fallback is message.
    /// </summary>
    public const string EscalationFallbackMessageKey = "__EscalationFallbackMessage__Voice";

    /// <summary>
    /// Input key holding whether the last fallback creates a support case by email.
    /// </summary>
    public const string EscalationLastFallbackEnabledKey = "__EscalationLastFallbackEnabled__Voice";

    /// <summary>
    /// Input key holding the support email for the last fallback.
    /// </summary>
    public const string EscalationLastFallbackEmailKey = "__EscalationLastFallbackEmail__Voice";

    /// <summary>
    /// Input key holding the transcript webhook URL.
    /// </summary>
    public const string TranscriptWebhookUrlKey = "__TranscriptWebhookUrl__Voice";

    /// <summary>
    /// Input key holding the transcript webhook signing secret.
    /// </summary>
    public const string TranscriptWebhookSecretKey = "__TranscriptWebhookSecret__Voice";

    /// <summary>The minimum length accepted for an optional transcript webhook signing secret.</summary>
    public const int MinTranscriptWebhookSecretLength = 16;

    /// <summary>
    /// Input key holding the tool-call cue sound URL.
    /// </summary>
    public const string SfxToolCallCueUrlKey = "__SfxToolCallCueUrl__Voice";

    /// <summary>
    /// Input key holding the ambience sound URL.
    /// </summary>
    public const string SfxAmbienceUrlKey = "__SfxAmbienceUrl__Voice";

    /// <summary>
    /// Input key holding the sound-effects enabled flag.
    /// </summary>
    public const string SfxEnabledKey = "__SfxEnabled__Voice";

    /// <summary>
    /// Input key holding the dynamic variables enabled flag.
    /// </summary>
    public const string VariablesEnabledKey = "__VariablesEnabled__Voice";

    /// <summary>The maximum number of host variable values one public session may supply.</summary>
    public const int MaxVariableOverrides = 20;

    /// <summary>The maximum length of one host variable value.</summary>
    public const int MaxVariableValueLength = 500;

    /// <summary>
    /// Input key holding the pronunciation enabled flag.
    /// </summary>
    public const string PronunciationEnabledKey = "__PronunciationEnabled__Voice";

    /// <summary>
    /// Input key holding the escalation enabled flag.
    /// </summary>
    public const string EscalationEnabledKey = "__EscalationEnabled__Voice";

    /// <summary>
    /// Input key holding the transcript webhook enabled flag.
    /// </summary>
    public const string TranscriptWebhookEnabledKey = "__TranscriptWebhookEnabled__Voice";

    /// <summary>
    /// Input key holding the personal-data categories to redact.
    /// </summary>
    public const string RedactionCategoriesKey = "__RedactionCategories__Voice";

    /// <summary>
    /// Input key holding the model that detects free-text personal data.
    /// </summary>
    public const string RedactionModelKey = "__ModelConfig__Redaction";

    /// <summary>
    /// Input key holding the pre-migration single redaction switch.
    /// </summary>
    public const string RedactionEnabledKey = "__RedactionEnabled__Voice";

    /// <summary>
    /// Input key holding the transcript-redaction switch.
    /// </summary>
    public const string RedactionTranscriptEnabledKey = "__RedactionTranscriptEnabled__Voice";

    /// <summary>
    /// Input key holding the recording-redaction switch.
    /// </summary>
    public const string RedactionRecordingEnabledKey = "__RedactionRecordingEnabled__Voice";

    /// <summary>
    /// Input key holding the tool-call cue enabled flag.
    /// </summary>
    public const string SfxToolCallCueEnabledKey = "__SfxToolCallCueEnabled__Voice";

    /// <summary>
    /// Input key holding the ambience enabled flag.
    /// </summary>
    public const string SfxAmbienceEnabledKey = "__SfxAmbienceEnabled__Voice";

    /// <summary>
    /// Engine modes accepted when publishing a VoiceAgent.
    /// </summary>
    public static readonly HashSet<string> AllowedEngineModes = new(StringComparer.OrdinalIgnoreCase)
    {
        "realtime",
        "pipeline"
    };

    /// <summary>
    /// Providers with an executable realtime transport in the voice runtime.
    /// </summary>
    public static readonly HashSet<string> AllowedRealtimeProviders = new(StringComparer.OrdinalIgnoreCase)
    {
        "openai",
        "azure",
        "gemini"
    };

    /// <summary>
    /// Noise-cancellation modes accepted when publishing a VoiceAgent.
    /// </summary>
    public static readonly HashSet<string> AllowedNoiseCancellationModes = new(StringComparer.OrdinalIgnoreCase)
    {
        "none",
        "auto",
        "standard"
    };

    /// <summary>
    /// Resolves a configured noise-cancellation mode to a publishable value.
    /// </summary>
    public static string NormalizeNoiseCancellation(string? value)
    {
        var mode = value?.Trim().ToLowerInvariant();
        return mode is not null && AllowedNoiseCancellationModes.Contains(mode) ? mode : "none";
    }

    /// <summary>
    /// Escalation fallbacks accepted when publishing a VoiceAgent.
    /// </summary>
    public static readonly HashSet<string> AllowedEscalationFallbacks = new(StringComparer.OrdinalIgnoreCase)
    {
        "reprompt",
        "message",
        "end"
    };

    /// <summary>
    /// Structural node types from the generic agent shape that are never allowed in a VoiceAgent.
    /// </summary>
    public static readonly HashSet<string> ForbiddenNodeTypes = new(StringComparer.OrdinalIgnoreCase)
    {
        "triggerNode",
        "plusNode",
        "plusFirstNode",
        "mergeBranchesNode",
        "branchStartNode",
        "branchNode1",
        "branchEndNode",
        "flowEndNode"
    };

    /// <summary>
    /// Validates that a parsed graph satisfies the VoiceAgent single-node shape.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <returns>An error message when invalid; otherwise, null.</returns>
    public static string? ValidateVoiceAgentGraph(ReactFlowDataModel? parsedFlow)
    {
        if (parsedFlow?.Nodes == null || parsedFlow.Nodes.Count == 0)
            return "Voice agent must contain a Voice AI node.";

        var aiNodes = parsedFlow.Nodes.Where(node =>
            string.Equals(node.Type, "aiNode", StringComparison.OrdinalIgnoreCase)).ToList();

        if (!aiNodes.Any(node => string.Equals(node.Data?.Name, VoiceAgentNodeName, StringComparison.OrdinalIgnoreCase)))
            return "Voice agent must contain a Voice AI node.";

        if (aiNodes.Count > 1)
            return "Voice agent must contain exactly one AI node.";

        var forbidden = parsedFlow.Nodes.FirstOrDefault(node => ForbiddenNodeTypes.Contains(node.Type ?? string.Empty));
        if (forbidden != null)
            return $"Voice agent cannot contain {forbidden.Type} nodes.";

        var unexpected = parsedFlow.Nodes.FirstOrDefault(node =>
            !string.Equals(node.Type, "aiNode", StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(node.Type, "modelNode", StringComparison.OrdinalIgnoreCase));
        if (unexpected != null)
            return $"Voice agent cannot contain {unexpected.Type} nodes.";

        var nodeIds = new HashSet<string>(parsedFlow.Nodes.Select(node => node.Id), StringComparer.OrdinalIgnoreCase);
        var dangling = (parsedFlow.Edges ?? []).Any(edge =>
            string.IsNullOrWhiteSpace(edge.Source) ||
            string.IsNullOrWhiteSpace(edge.Target) ||
            !nodeIds.Contains(edge.Source) ||
            !nodeIds.Contains(edge.Target));
        if (dangling)
            return "Voice agent contains an edge with a missing source or target.";

        return null;
    }

    /// <summary>
    /// Validates the VoiceAgent conversation behaviour: an introduction is required
    /// only when the AI speaks first.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <returns>An error message when invalid; otherwise, null.</returns>
    public static string? ValidateVoiceAgentConversation(ReactFlowDataModel? parsedFlow)
    {
        var voiceNode = FindVoiceAgentNode(parsedFlow);
        if (voiceNode is null)
            return null;

        if (!string.Equals(GetInputString(voiceNode, FirstSpeakerKey), "ai", StringComparison.OrdinalIgnoreCase))
            return null;

        if (!string.IsNullOrWhiteSpace(GetInputString(voiceNode, IntroductionKey)))
            return null;

        return "Voice agent introduction is required when the AI speaks first.";
    }

    /// <summary>
    /// Validates the VoiceAgent engine selection: the mode must be supported and the
    /// provider/model pair must be executable for that mode.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <returns>An error message when invalid; otherwise, null.</returns>
    public static string? ValidateVoiceAgentEngine(ReactFlowDataModel? parsedFlow)
    {
        var voiceNode = FindVoiceAgentNode(parsedFlow);
        if (voiceNode is null)
            return null;

        var engineMode = GetInputString(voiceNode, EngineModeKey);
        var mode = string.IsNullOrWhiteSpace(engineMode) ? "pipeline" : engineMode.Trim();

        if (!AllowedEngineModes.Contains(mode))
            return $"Voice agent engine mode '{engineMode}' is not supported. Supported modes: realtime, pipeline.";

        if (ValidateNoiseCancellation(voiceNode) is string noiseCancellationError)
            return noiseCancellationError;

        return string.Equals(mode, "realtime", StringComparison.OrdinalIgnoreCase)
            ? ValidateRealtimeEngine(voiceNode)
            : ValidatePipelineEngine(voiceNode);
    }

    /// <summary>
    /// Validates that the VoiceAgent models for its engine mode are enabled for the tenant.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <param name="enabledModels">The tenant-enabled models with provider, model, and capability.</param>
    /// <returns>An error message when a model is not enabled; otherwise, null.</returns>
    public static string? ValidateVoiceAgentModelsEnabled(
        ReactFlowDataModel? parsedFlow,
        IEnumerable<(string Provider, string Model, string? Capability)> enabledModels)
    {
        var voiceNode = FindVoiceAgentNode(parsedFlow);
        if (voiceNode is null)
            return null;

        var enabled = enabledModels.ToList();

        // IMPORTANT NOTE: publishing requires a redaction model when redaction is enabled
        // with categories; this check still rejects a partial pair or an unusable model.
        var redactionSettings = ReadRedactionSettings(GetVoiceAgentNodeConfig(parsedFlow));
        if (redactionSettings.Enabled && redactionSettings.Categories.Count > 0)
        {
            var redactionProvider = redactionSettings.Ai?.Provider;
            var redactionModel = redactionSettings.Ai?.Model;

            if (string.IsNullOrWhiteSpace(redactionProvider) ||
                string.IsNullOrWhiteSpace(redactionModel))
                return "Voice agent redaction needs a model. Pick a provider and model, or turn personal data redaction off.";

            if (!IsModelEnabled(redactionProvider, redactionModel, "Text", enabled))
                return $"Voice agent redaction model '{redactionModel}' is not enabled for this tenant.";
        }

        if (string.Equals(GetInputString(voiceNode, EngineModeKey)?.Trim(), "realtime", StringComparison.OrdinalIgnoreCase))
        {
            var realtimeProvider = GetInputObjectField(voiceNode, RealtimeVoiceKey, "provider");
            var realtimeModel = GetInputObjectField(voiceNode, RealtimeVoiceKey, "model");

            if (string.IsNullOrWhiteSpace(realtimeProvider) || string.IsNullOrWhiteSpace(realtimeModel))
                return null;

            return IsModelEnabled(realtimeProvider, realtimeModel, "Realtime", enabled)
                ? null
                : $"Voice agent realtime model '{realtimeModel}' is not enabled for this tenant.";
        }

        // IMPORTANT NOTE: voice models are assumed to come from tenant providers (the voice builder hides
        // BYOK), revisit when BYOK is exposed in the voice builder.
        var components = new (string Key, string Label, string Capability)[]
        {
            (PipelineSpeechToTextKey, "speech-to-text", "Stt"),
            (PipelineLlmKey, "language model", "Text"),
            (PipelineTextToSpeechKey, "text-to-speech", "Tts")
        };

        foreach (var component in components)
        {
            var provider = GetInputObjectField(voiceNode, component.Key, "provider");
            var model = GetInputObjectField(voiceNode, component.Key, "model");

            if (IsModelEnabled(provider, model, component.Capability, enabled))
                continue;

            return $"Voice agent {component.Label} model '{model}' is not enabled for this tenant.";
        }

        return null;
    }

    /// <summary>
    /// Validates the VoiceAgent escalation configuration: a rules array is validated rule by
    /// rule, and the legacy single-destination shape keeps its existing checks.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <param name="tenantSipDomain">The tenant default SIP domain, when one is configured.</param>
    /// <returns>An error message when invalid; otherwise, null.</returns>
    public static string? ValidateVoiceAgentEscalation(
        ReactFlowDataModel? parsedFlow,
        string? tenantSipDomain = null)
    {
        var voiceNode = FindVoiceAgentNode(parsedFlow);
        if (voiceNode is null)
            return null;

        return VoiceEscalationRules.Validate(GetVoiceAgentNodeConfig(parsedFlow), tenantSipDomain);
    }

    /// <summary>
    /// Reads the configured manager target from a parsed VoiceAgent graph.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <returns>The trimmed target, or null when unset.</returns>
    public static string? GetManagerAgentTarget(ReactFlowDataModel? parsedFlow)
    {
        var target = GetInputString(FindVoiceAgentNode(parsedFlow), ManagerAgentKey);
        return string.IsNullOrWhiteSpace(target) ? null : target.Trim();
    }

    /// <summary>
    /// Validates the VoiceAgent transcript webhook: when explicitly enabled, the URL must be an
    /// absolute https endpoint. A missing toggle keeps legacy flows publishable without a URL.
    /// A set signing secret must be plain text of at least 16 characters.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <returns>An error message when invalid; otherwise, null.</returns>
    public static string? ValidateVoiceAgentTranscriptWebhook(ReactFlowDataModel? parsedFlow)
    {
        var voiceNode = FindVoiceAgentNode(parsedFlow);
        if (voiceNode is null)
            return null;

        var enabled = GetInputBool(voiceNode, TranscriptWebhookEnabledKey);
        var url = GetInputString(voiceNode, TranscriptWebhookUrlKey);
        if (enabled == true && string.IsNullOrWhiteSpace(url))
            return "Voice agent transcript webhook URL is required when the webhook is enabled.";

        if (enabled != false && !string.IsNullOrWhiteSpace(url) && !IsAbsoluteHttpsUrl(url))
            return "Voice agent transcript webhook URL must be an absolute https URL.";

        if (HasUnsupportedTranscriptWebhookSecret(voiceNode))
            return "Voice agent transcript webhook signing secret must be re-entered as plain text.";

        var secret = ReadTranscriptWebhookSecret(voiceNode);
        if (secret is not null && secret.Length < MinTranscriptWebhookSecretLength)
            return $"Voice agent transcript webhook signing secret must be at least {MinTranscriptWebhookSecretLength} characters.";

        return null;
    }

    private static bool IsAbsoluteHttpsUrl(string value) =>
        Uri.TryCreate(value.Trim(), UriKind.Absolute, out var uri) &&
        uri.Scheme == Uri.UriSchemeHttps &&
        !string.IsNullOrWhiteSpace(uri.Host) &&
        string.IsNullOrEmpty(uri.UserInfo);

    private static string? ValidateNoiseCancellation(ReactFlowNodeModel voiceNode)
    {
        var configured = GetInputString(voiceNode, NoiseCancellationKey);
        var mode = string.IsNullOrWhiteSpace(configured) ? "none" : configured.Trim();

        if (AllowedNoiseCancellationModes.Contains(mode))
            return null;

        return $"Voice agent noise cancellation mode '{mode}' is not available yet. Supported modes: "
            + string.Join(", ", AllowedNoiseCancellationModes.OrderBy(name => name, StringComparer.Ordinal)) + ".";
    }

    private static string? ValidateRealtimeEngine(ReactFlowNodeModel voiceNode)
    {
        var provider = GetInputObjectField(voiceNode, RealtimeVoiceKey, "provider");
        var model = GetInputObjectField(voiceNode, RealtimeVoiceKey, "model");

        if (string.IsNullOrWhiteSpace(provider) || string.IsNullOrWhiteSpace(model))
            return "Realtime engine mode requires a realtime provider and model.";

        var normalizedProvider = NormalizeRealtimeProvider(provider);
        if (!AllowedRealtimeProviders.Contains(normalizedProvider))
            return $"Realtime voice provider '{provider}' is not supported. Supported providers: "
                + string.Join(", ", AllowedRealtimeProviders.OrderBy(name => name, StringComparer.Ordinal)) + ".";

        // IMPORTANT NOTE: realtime voice is BYOK only; the factory also accepts credential_id.
        if (string.IsNullOrWhiteSpace(GetInputObjectField(voiceNode, RealtimeVoiceKey, "credential_name")) &&
            string.IsNullOrWhiteSpace(GetInputObjectField(voiceNode, RealtimeVoiceKey, "credential_id")))
            return "Realtime engine mode requires a BYOK credential.";

        return null;
    }

    private static string? ValidatePipelineEngine(ReactFlowNodeModel voiceNode)
    {
        var components = new (string Key, string Label)[]
        {
            (PipelineSpeechToTextKey, "speech-to-text"),
            (PipelineLlmKey, "language model"),
            (PipelineTextToSpeechKey, "text-to-speech")
        };

        foreach (var component in components)
        {
            var provider = GetInputObjectField(voiceNode, component.Key, "provider");
            var model = GetInputObjectField(voiceNode, component.Key, "model");

            if (IsUnsupportedProviderName(provider) || IsUnsupportedProviderName(model))
                return $"Voice agent provider '{provider ?? model}' is not supported.";

            if (string.IsNullOrWhiteSpace(provider) || string.IsNullOrWhiteSpace(model))
                return $"Pipeline engine mode requires a {component.Label} provider and model.";
        }

        return null;
    }

    internal static bool IsModelEnabled(
        string? provider,
        string? model,
        string capability,
        List<(string Provider, string Model, string? Capability)> enabledModels)
    {
        var normalizedProvider = NormalizeModelProvider(provider);
        var normalizedModel = model?.Trim();

        return enabledModels.Any(enabled =>
            string.Equals(NormalizeModelProvider(enabled.Provider), normalizedProvider, StringComparison.Ordinal) &&
            string.Equals(enabled.Model?.Trim(), normalizedModel, StringComparison.Ordinal) &&
            IsCapabilityEnabled(enabled.Capability, capability));
    }

    private static bool IsCapabilityEnabled(string? capability, string requiredCapability)
    {
        var normalized = string.IsNullOrWhiteSpace(capability) ? "Text" : capability.Trim();

        return string.Equals(normalized, requiredCapability, StringComparison.OrdinalIgnoreCase);
    }

    private static string NormalizeModelProvider(string? provider)
    {
        var normalized = new string((provider ?? string.Empty)
            .Where(character => character != '_' && character != '-' && !char.IsWhiteSpace(character))
            .ToArray()).ToLowerInvariant();

        return normalized switch
        {
            "googlegemini" or "google" or "googleai" => "gemini",
            _ => normalized,
        };
    }

    private static bool IsUnsupportedProviderName(string? value) =>
        value is not null && value.Contains("ultravox", StringComparison.OrdinalIgnoreCase);

    private static string NormalizeRealtimeProvider(string? value)
    {
        var trimmed = value?.Trim() ?? string.Empty;
        return trimmed.ToLowerInvariant() switch
        {
            "googlegemini" or "google" or "google_gemini" or "googleai" => "gemini",
            _ => trimmed
        };
    }

    private static string? GetInputObjectField(ReactFlowNodeModel? node, string key, string property)
    {
        var input = node?.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, key, StringComparison.OrdinalIgnoreCase));
        if (input?.Value is not JsonElement element || element.ValueKind != JsonValueKind.Object)
            return null;

        return element.TryGetProperty(property, out var property_) && property_.ValueKind == JsonValueKind.String
            ? property_.GetString()
            : null;
    }

    /// <summary>
    /// Reads the who-speaks-first value from a persisted VoiceAgent ReactFlow object.
    /// Defaults to <c>human</c> when unset or unparseable so callers never open a
    /// conversation with an AI message by accident.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns><c>ai</c> or <c>human</c>.</returns>
    public static string GetFirstSpeaker(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);
        var voiceNode = FindVoiceAgentNode(parsedFlow);
        var firstSpeaker = GetInputString(voiceNode, FirstSpeakerKey);

        return string.Equals(firstSpeaker, "ai", StringComparison.OrdinalIgnoreCase) ? "ai" : "human";
    }

    /// <summary>
    /// Reads the model that answers the caller from a persisted VoiceAgent ReactFlow object:
    /// the realtime model in realtime mode, otherwise the pipeline language model.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns>The model identifier, or an empty string when none is configured.</returns>
    public static string GetLanguageModel(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);
        var voiceNode = FindVoiceAgentNode(parsedFlow);
        var isRealtime = string.Equals(
            GetInputString(voiceNode, EngineModeKey)?.Trim(), "realtime", StringComparison.OrdinalIgnoreCase);

        return GetInputObjectField(voiceNode, isRealtime ? RealtimeVoiceKey : PipelineLlmKey, "model")?.Trim()
            ?? string.Empty;
    }

    /// <summary>
    /// Reports whether call recording is enabled for a persisted VoiceAgent graph.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns><c>true</c> only when the toggle is explicitly enabled.</returns>
    public static bool GetCallRecording(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);
        var voiceNode = FindVoiceAgentNode(parsedFlow);

        return GetInputBool(voiceNode, CallRecordingKey) == true;
    }

    /// <summary>
    /// Reports whether the caller must consent before a persisted VoiceAgent graph records a call.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns><c>false</c> only when the toggle is explicitly disabled.</returns>
    public static bool GetCallRecordingConsentRequired(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);
        var voiceNode = FindVoiceAgentNode(parsedFlow);

        return GetInputBool(voiceNode, CallRecordingConsentRequiredKey) != false;
    }

    /// <summary>
    /// Reads the configured introduction from a persisted VoiceAgent ReactFlow object.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns>The introduction text, or an empty string when unset.</returns>
    public static string GetIntroduction(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);
        var voiceNode = FindVoiceAgentNode(parsedFlow);

        return GetInputString(voiceNode, IntroductionKey) ?? string.Empty;
    }

    /// <summary>
    /// Reads the configured transcript webhook URL from a persisted VoiceAgent
    /// ReactFlow object, or null when unset.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns>The webhook URL, or null when unset.</returns>
    public static string? GetTranscriptWebhookUrl(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);
        var voiceNode = FindVoiceAgentNode(parsedFlow);

        return GetInputString(voiceNode, TranscriptWebhookUrlKey);
    }

    /// <summary>
    /// Reads the optional plain-text transcript webhook signing secret from a
    /// persisted VoiceAgent ReactFlow object, or null when unset.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns>The signing secret exactly as stored, or null when unset.</returns>
    public static string? GetTranscriptWebhookSecret(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);
        var voiceNode = FindVoiceAgentNode(parsedFlow);

        return ReadTranscriptWebhookSecret(voiceNode);
    }

    /// <summary>
    /// Returns a persisted VoiceAgent ReactFlow object with any transcript webhook signing
    /// secret replaced by an empty string, for read responses that must not expose it.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns>The redacted JSON, or the input unchanged when it has no secret or cannot be parsed.</returns>
    public static string? RedactTranscriptWebhookSecret(string? reactFlowObject)
    {
        if (string.IsNullOrWhiteSpace(reactFlowObject))
            return reactFlowObject;

        JsonObject? root;
        try
        {
            root = JsonNode.Parse(reactFlowObject) as JsonObject;
        }
        catch (System.Text.Json.JsonException)
        {
            return reactFlowObject;
        }

        if (root is null)
            return reactFlowObject;

        if (!TryGetProperty(root, "nodes", out var nodesNode)
            || nodesNode is not JsonArray nodes)
            return reactFlowObject;

        var redacted = false;
        foreach (var node in nodes)
        {
            if (node is not JsonObject nodeObject
                || !TryGetProperty(nodeObject, "type", out var typeNode)
                || !IsStringValue(typeNode, "aiNode")
                || !TryGetProperty(nodeObject, "data", out var dataNode)
                || dataNode is not JsonObject data
                || !TryGetProperty(data, "name", out var nameNode)
                || !IsStringValue(nameNode, VoiceAgentNodeName)
                || !TryGetProperty(data, "inputs", out var inputsNode)
                || inputsNode is not JsonArray inputs)
                continue;

            foreach (var input in inputs)
            {
                if (input is not JsonObject inputObject
                    || !TryGetProperty(inputObject, "key", out var keyNode)
                    || !IsStringValue(keyNode, TranscriptWebhookSecretKey))
                    continue;

                foreach (var propertyName in inputObject
                    .Select(property => property.Key)
                    .Where(key => string.Equals(key, "value", StringComparison.OrdinalIgnoreCase))
                    .ToList())
                {
                    inputObject[propertyName] = "";
                    redacted = true;
                }
            }
        }

        return redacted ? root.ToJsonString() : reactFlowObject;
    }

    private static bool TryGetProperty(JsonObject obj, string name, out JsonNode? value)
    {
        foreach (var property in obj)
        {
            if (!string.Equals(property.Key, name, StringComparison.OrdinalIgnoreCase))
                continue;

            value = property.Value;
            return true;
        }

        value = null;
        return false;
    }

    private static bool IsStringValue(JsonNode? node, string expected) =>
        node is JsonValue value &&
        value.TryGetValue<string>(out var text) &&
        string.Equals(text, expected, StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// Reports whether the persisted graph stores a non-string transcript webhook
    /// signing secret, such as a legacy Vault credential reference.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns><c>true</c> when the stored value is neither a string nor null.</returns>
    public static bool HasUnsupportedTranscriptWebhookSecret(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);
        var voiceNode = FindVoiceAgentNode(parsedFlow);

        return HasUnsupportedTranscriptWebhookSecret(voiceNode);
    }

    private static bool HasUnsupportedTranscriptWebhookSecret(ReactFlowNodeModel? voiceNode)
    {
        var input = FindTranscriptWebhookSecretInput(voiceNode);
        return input?.Value switch
        {
            null => false,
            string => false,
            JsonElement element => element.ValueKind is not (JsonValueKind.String or JsonValueKind.Null or JsonValueKind.Undefined),
            _ => true,
        };
    }

    private static ReactFlowNodeInput? FindTranscriptWebhookSecretInput(ReactFlowNodeModel? voiceNode) =>
        voiceNode?.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, TranscriptWebhookSecretKey, StringComparison.OrdinalIgnoreCase));

    private static string? ReadTranscriptWebhookSecret(ReactFlowNodeModel? voiceNode)
    {
        var input = FindTranscriptWebhookSecretInput(voiceNode);
        var value = input?.Value switch
        {
            JsonElement element when element.ValueKind == JsonValueKind.String => element.GetString(),
            string text => text,
            _ => null,
        };
        return string.IsNullOrEmpty(value) ? null : value;
    }

    /// <summary>
    /// Reports whether the VoiceAgent transcript webhook is enabled for a persisted graph;
    /// an absent toggle keeps the legacy enabled behavior.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns><c>false</c> only when the toggle is explicitly disabled.</returns>
    public static bool IsTranscriptWebhookEnabled(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);
        var voiceNode = FindVoiceAgentNode(parsedFlow);

        return GetInputBool(voiceNode, TranscriptWebhookEnabledKey) != false;
    }

    /// <summary>
    /// Reads the personal-data protection policy from a persisted VoiceAgent ReactFlow object.
    /// </summary>
    /// <param name="reactFlowObject">The persisted ReactFlow object JSON.</param>
    /// <returns>The effective policy.</returns>
    public static VoiceRedactionSettings GetRedactionSettings(string? reactFlowObject)
    {
        var parsedFlow = TryParseFlow(reactFlowObject);

        return ReadRedactionSettings(GetVoiceAgentNodeConfig(parsedFlow));
    }

    /// <summary>
    /// Reads the personal-data protection policy from the Voice AI node's keyed configuration.
    /// </summary>
    /// <param name="nodeConfig">The Voice AI node configuration.</param>
    /// <returns>The effective policy.</returns>
    public static VoiceRedactionSettings ReadRedactionSettings(JsonObject? nodeConfig)
    {
        var legacyEnabled = GetConfigBool(nodeConfig, RedactionEnabledKey);
        var transcriptEnabled = GetConfigBool(nodeConfig, RedactionTranscriptEnabledKey) ?? legacyEnabled ?? true;
        var recordingEnabled = GetConfigBool(nodeConfig, RedactionRecordingEnabledKey) ?? legacyEnabled ?? true;
        var categories = ReadRedactionCategories(nodeConfig);
        var aiConfig = GetConfigObject(nodeConfig, RedactionModelKey);
        var ai = aiConfig is not null
            ? new VoiceRedactionAiSettings
            {
                Provider = GetConfigString(aiConfig, "provider"),
                Model = GetConfigString(aiConfig, "model"),
                CredentialName = CredentialReferenceUtil.Resolve(aiConfig),
            }
            : new VoiceRedactionAiSettings();

        // IMPORTANT NOTE: pre-migration agents treated an empty list as "redact every known
        // category"; seeding the legacy set keeps their protection after the semantic change.
        if (legacyEnabled == true && categories.Count == 0)
            categories = [.. VoiceRedactionSettings.LegacyCategories
                .Select(name => new VoiceRedactionCategory { Name = name })];

        return VoiceRedactionSettings.Effective(new VoiceRedactionSettings
        {
            TranscriptEnabled = transcriptEnabled,
            RecordingEnabled = recordingEnabled,
            Categories = categories,
            Ai = ai,
        });
    }

    /// <summary>
    /// Validates the redaction categories and model before a VoiceAgent is published.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <returns>An error message when invalid; otherwise, null.</returns>
    public static string? ValidateVoiceAgentRedaction(ReactFlowDataModel? parsedFlow)
    {
        var nodeConfig = GetVoiceAgentNodeConfig(parsedFlow);
        if (nodeConfig is null)
            return null;

        if (nodeConfig.TryGetPropertyValue(RedactionCategoriesKey, out var value) &&
            value is JsonArray categories)
        {
            if (categories.Count > VoiceRedactionSettings.MaxCategories)
                return $"Voice agent cannot define more than {VoiceRedactionSettings.MaxCategories} redaction categories.";

            var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var category in categories)
            {
                var name = category switch
                {
                    JsonValue entry when entry.TryGetValue<string>(out var legacyName) => legacyName?.Trim(),
                    JsonObject rule => GetConfigString(rule, "name")?.Trim(),
                    _ => null,
                };
                if (string.IsNullOrEmpty(name))
                    return "Every redaction category needs a name.";
                if (name.Length > VoiceRedactionSettings.MaxNameLength)
                    return $"Redaction category \"{DisplayName(name)}\" needs a name of {VoiceRedactionSettings.MaxNameLength} characters or fewer.";
                if (!names.Add(name))
                    return $"Redaction category \"{DisplayName(name)}\" is listed more than once.";
            }
        }

        // IMPORTANT NOTE: without a model nothing can be redacted; allow it only when
        // every path is off or no category is configured, so publishing never leaves
        // raw transcripts behind.
        var settings = ReadRedactionSettings(nodeConfig);
        if (settings.Enabled &&
            settings.Categories.Count > 0 &&
            (string.IsNullOrWhiteSpace(settings.Ai?.Provider) ||
             string.IsNullOrWhiteSpace(settings.Ai?.Model)))
            return "Voice agent redaction needs a model. Pick a provider and model, or turn personal data redaction off.";

        return null;
    }

    private static string DisplayName(string name) =>
        string.Concat(name.Where(character => !char.IsControl(character)));

    /// <summary>
    /// Normalizes a template VoiceAgent schema to the single-node shape while preserving all
    /// other fields. Falls back to the default VoiceAgent graph when no Voice AI node is
    /// present or the schema is unparseable.
    /// </summary>
    /// <param name="schema">The template schema JSON.</param>
    /// <param name="fallbackSchema">Default VoiceAgent graph used when normalization is impossible.</param>
    /// <returns>A VoiceAgent-shaped schema JSON.</returns>
    public static string NormalizeVoiceAgentSchema(string? schema, string fallbackSchema)
    {
        JsonObject? root;
        try
        {
            if (string.IsNullOrWhiteSpace(schema))
                return fallbackSchema;

            root = JsonNode.Parse(schema)?.AsObject();
            if (root == null)
                return fallbackSchema;
        }
        catch (System.Text.Json.JsonException)
        {
            return fallbackSchema;
        }

        var nodes = root["nodes"]?.AsArray() ?? root["Nodes"]?.AsArray();
        if (nodes == null)
            return fallbackSchema;

        var hasVoiceNode = nodes.Any(node =>
            string.Equals(node?["type"]?.GetValue<string>(), "aiNode", StringComparison.OrdinalIgnoreCase) &&
            string.Equals(node?["data"]?["name"]?.GetValue<string>(), VoiceAgentNodeName, StringComparison.OrdinalIgnoreCase));
        if (!hasVoiceNode)
            return fallbackSchema;

        var survivingIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        for (var i = nodes.Count - 1; i >= 0; i--)
        {
            var type = nodes[i]?["type"]?.GetValue<string>() ?? string.Empty;
            if (ForbiddenNodeTypes.Contains(type))
            {
                nodes.RemoveAt(i);
                continue;
            }

            var id = nodes[i]?["id"]?.GetValue<string>();
            if (!string.IsNullOrWhiteSpace(id))
                survivingIds.Add(id!);
        }

        var edges = root["edges"]?.AsArray() ?? root["Edges"]?.AsArray();
        if (edges != null)
        {
            for (var i = edges.Count - 1; i >= 0; i--)
            {
                var source = edges[i]?["source"]?.GetValue<string>();
                var target = edges[i]?["target"]?.GetValue<string>();
                if (string.IsNullOrWhiteSpace(source) ||
                    string.IsNullOrWhiteSpace(target) ||
                    !survivingIds.Contains(source!) ||
                    !survivingIds.Contains(target!))
                {
                    edges.RemoveAt(i);
                }
            }
        }

        return root.ToJsonString();
    }

    /// <summary>
    /// Parses a ReactFlow object without throwing, returning null when invalid.
    /// ReactFlowHelper.Parse throws InvalidOperationException on malformed JSON.
    /// </summary>
    public static ReactFlowDataModel? TryParseFlow(string? reactFlowObject)
    {
        try
        {
            return ReactFlowHelper.Parse(reactFlowObject);
        }
        catch (InvalidOperationException)
        {
            return null;
        }
    }

    /// <summary>
    /// Converts the Voice AI node inputs into the keyed configuration object used
    /// by the voice settings factory.
    /// </summary>
    /// <param name="parsedFlow">The parsed ReactFlow object.</param>
    /// <returns>The node configuration, or null when the Voice AI node is absent.</returns>
    public static JsonObject? GetVoiceAgentNodeConfig(ReactFlowDataModel? parsedFlow)
    {
        var voiceNode = FindVoiceAgentNode(parsedFlow);
        if (voiceNode?.Data?.Inputs is not { Count: > 0 })
            return null;

        var config = new JsonObject();
        foreach (var input in voiceNode.Data.Inputs)
        {
            if (string.IsNullOrWhiteSpace(input.Key) || input.Value is null)
                continue;

            if (ToConfigNode(input.Value) is JsonNode node)
                config[input.Key] = node;
        }

        return config;
    }

    /// <summary>
    /// Returns the variable names a VoiceAgent declares for template substitution.
    /// </summary>
    /// <param name="nodeConfig">The keyed Voice AI node configuration.</param>
    public static HashSet<string> GetDeclaredVariableKeys(JsonObject? nodeConfig)
    {
        var keys = new HashSet<string>(StringComparer.Ordinal);
        if (nodeConfig is null ||
            GetConfigBool(nodeConfig, VariablesEnabledKey) == false ||
            !nodeConfig.TryGetPropertyValue(VariablesKey, out var value) ||
            value is not JsonObject variables)
            return keys;

        foreach (var pair in variables)
        {
            if (!string.IsNullOrWhiteSpace(pair.Key))
                keys.Add(pair.Key);
        }

        return keys;
    }

    /// <summary>
    /// Validates host-supplied variable values against the VoiceAgent's declared variables.
    /// </summary>
    /// <param name="nodeConfig">The keyed Voice AI node configuration.</param>
    /// <param name="overrides">The host-supplied values, or null when none were sent.</param>
    /// <returns>An error message when invalid; otherwise, null.</returns>
    public static string? ValidateVariableOverrides(
        JsonObject? nodeConfig,
        IReadOnlyDictionary<string, string>? overrides)
    {
        if (overrides is null || overrides.Count == 0)
            return null;

        if (overrides.Count > MaxVariableOverrides)
            return $"At most {MaxVariableOverrides} variables can be supplied.";

        var declared = GetDeclaredVariableKeys(nodeConfig);
        foreach (var pair in overrides)
        {
            if (!declared.Contains(pair.Key))
                return $"Variable '{pair.Key}' is not configured for this agent.";
            if (pair.Value is null || pair.Value.Length > MaxVariableValueLength)
                return $"Variable '{pair.Key}' cannot exceed {MaxVariableValueLength} characters.";
        }

        return null;
    }

    private static JsonNode? ToConfigNode(object value)
    {
        try
        {
            return value is JsonElement element
                ? JsonNode.Parse(element.GetRawText())
                : JsonNode.Parse(System.Text.Json.JsonSerializer.Serialize(value));
        }
        catch (System.Text.Json.JsonException)
        {
            return null;
        }
    }

    private static ReactFlowNodeModel? FindVoiceAgentNode(ReactFlowDataModel? parsedFlow) =>
        parsedFlow?.Nodes?.FirstOrDefault(node =>
            string.Equals(node.Type, "aiNode", StringComparison.OrdinalIgnoreCase) &&
            string.Equals(node.Data?.Name, VoiceAgentNodeName, StringComparison.OrdinalIgnoreCase));

    private static string? GetInputString(ReactFlowNodeModel? node, string key)
    {
        var input = node?.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, key, StringComparison.OrdinalIgnoreCase));
        if (input?.Value is null)
            return null;

        if (input.Value is JsonElement element)
            return element.ValueKind == JsonValueKind.String ? element.GetString() : element.ToString();

        return input.Value.ToString();
    }

    private static List<VoiceRedactionCategory> ReadRedactionCategories(JsonObject? nodeConfig)
    {
        if (nodeConfig is null ||
            !nodeConfig.TryGetPropertyValue(RedactionCategoriesKey, out var value) ||
            value is not JsonArray categories)
            return [];

        var result = new List<VoiceRedactionCategory>();
        foreach (var item in categories)
        {
            if (item is JsonValue legacyValue && legacyValue.TryGetValue<string>(out var legacyName))
            {
                if (!string.IsNullOrWhiteSpace(legacyName))
                    result.Add(new VoiceRedactionCategory { Name = legacyName.Trim() });
                continue;
            }

            if (item is not JsonObject rule)
                continue;

            var name = GetConfigString(rule, "name")?.Trim();
            if (!string.IsNullOrWhiteSpace(name))
                result.Add(new VoiceRedactionCategory { Name = name });
        }

        return result;
    }

    private static string? GetConfigString(JsonObject? config, string key) =>
        config is not null &&
        config.TryGetPropertyValue(key, out var value) &&
        value is JsonValue jsonValue &&
        jsonValue.TryGetValue<string>(out var text)
            ? text
            : null;

    private static JsonObject? GetConfigObject(JsonObject? config, string key)
    {
        if (config is null)
            return null;

        foreach (var (name, value) in config)
        {
            if (string.Equals(name, key, StringComparison.OrdinalIgnoreCase) && value is JsonObject obj)
                return obj;
        }

        return null;
    }

    private static bool? GetConfigBool(JsonObject? config, string key)
    {
        if (config is null || !config.TryGetPropertyValue(key, out var value) || value is null)
            return null;

        if (value is JsonValue jsonValue && jsonValue.TryGetValue<bool>(out var boolean))
            return boolean;

        return bool.TryParse(value.ToString(), out var parsed) ? parsed : null;
    }

    private static bool? GetInputBool(ReactFlowNodeModel? node, string key)
    {
        var input = node?.Data?.Inputs?.FirstOrDefault(i =>
            string.Equals(i.Key, key, StringComparison.OrdinalIgnoreCase));
        if (input?.Value is null)
            return null;

        if (input.Value is JsonElement element)
        {
            return element.ValueKind switch
            {
                JsonValueKind.True => true,
                JsonValueKind.False => false,
                JsonValueKind.String when bool.TryParse(element.GetString(), out var parsed) => parsed,
                _ => null,
            };
        }

        return input.Value is bool boolean ? boolean : null;
    }
}
