using System.Globalization;
using WorkspaceAPIs.Features.VoiceSessions.DTOs;
using WorkspaceAPIs.Features.VoiceTelephony;

namespace WorkspaceAPIs.Features.VoiceSessions.Service;

/// <summary>
/// Builds resolved VoiceAgent settings without database, HTTP, or user-context side effects.
/// </summary>
public static class VoiceAgentSettingsFactory
{
    /// <summary>The guidance that keeps generated text suitable for speech.</summary>
    public const string SpokenStyleGuidance =
        "Use short sentences and plain spoken language. Do not use Markdown, bullet points, numbered lists, or other formatting.";

    private static readonly Regex VoiceVariablePattern =
        new(@"\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}", RegexOptions.Compiled | RegexOptions.CultureInvariant);

    /// <summary>
    /// Creates resolved settings from one persisted Voice AI node configuration.
    /// </summary>
    public static VoiceAgentSettingsDto Create(
        Guid flowVersionId,
        Guid flowId,
        string? agentName,
        JsonObject nodeConfig,
        string tenantContainer,
        string tenantSipDomain,
        IReadOnlyList<VoiceManagerAgentSettingsDto>? managerChain = null,
        IReadOnlyDictionary<string, string>? variableOverrides = null)
    {
        var variables = ReadVariables(nodeConfig, variableOverrides);
        var persona = ReadPersona(nodeConfig, variables);
        var firstSpeaker = NormalizeFirstSpeaker(GetString(nodeConfig, VoiceAgentGraphHelpers.FirstSpeakerKey));
        var introduction = string.Equals(firstSpeaker, "ai", StringComparison.Ordinal)
            ? ResolveVariables(nodeConfig, GetString(nodeConfig, VoiceAgentGraphHelpers.IntroductionKey), variables)
            : null;

        return new VoiceAgentSettingsDto
        {
            FlowVersionId = flowVersionId,
            FlowId = flowId,
            AgentName = agentName ?? string.Empty,
            EngineMode = NormalizeEngineMode(GetString(nodeConfig, VoiceAgentGraphHelpers.EngineModeKey)),
            PreemptiveGeneration = GetBool(nodeConfig, VoiceAgentGraphHelpers.PreemptiveGenerationKey) == true,
            CallRecording = GetBool(nodeConfig, VoiceAgentGraphHelpers.CallRecordingKey) == true,
            CallRecordingConsentRequired =
                GetBool(nodeConfig, VoiceAgentGraphHelpers.CallRecordingConsentRequiredKey) ?? true,
            TenantContainer = tenantContainer,
            NoiseCancellation = VoiceAgentGraphHelpers.NormalizeNoiseCancellation(
                GetString(nodeConfig, VoiceAgentGraphHelpers.NoiseCancellationKey)),
            FirstSpeaker = firstSpeaker,
            Introduction = introduction,
            Llm = ReadModel(GetObject(nodeConfig, VoiceAgentGraphHelpers.PipelineLlmKey)),
            Stt = ReadModel(GetObject(nodeConfig, VoiceAgentGraphHelpers.PipelineSpeechToTextKey)),
            Tts = ReadModel(GetObject(nodeConfig, VoiceAgentGraphHelpers.PipelineTextToSpeechKey)),
            Realtime = ReadModel(GetObject(nodeConfig, VoiceAgentGraphHelpers.RealtimeVoiceKey)),
            TtsVoice = ReadOutput(GetObject(nodeConfig, VoiceAgentGraphHelpers.PipelineVoiceKey)),
            Persona = persona,
            SpokenStyleGuidance = SpokenStyleGuidance,
            Tools = ReadTools(GetArray(nodeConfig, VoiceAgentGraphHelpers.ToolsConfigKey)),
            KnowledgeBase = ReadKnowledgeBase(GetObject(nodeConfig, VoiceAgentGraphHelpers.KnowledgeBaseConfigKey)),
            Skills = ReadStringArray(GetObject(nodeConfig, VoiceAgentGraphHelpers.SkillsConfigKey), "skills"),
            Memory = ReadMemory(GetObject(nodeConfig, VoiceAgentGraphHelpers.MemoryConfigKey)),
            Variables = variables,
            Pronunciations = ReadPronunciations(nodeConfig),
            SoundEffects = ReadSoundEffects(nodeConfig),
            ManagerChain = managerChain?.ToList() ?? [],
            Escalation = ReadEscalation(nodeConfig, tenantSipDomain),
            Redaction = ReadRedaction(nodeConfig),
        };
    }

    // IMPORTANT NOTE: the worker never reads a telephony block; each SIP destination
    // carries its resolved URI, and the credential name stays in WorkspaceAPIs.
    private static VoiceEscalationSettingsDto ReadEscalation(JsonObject nodeConfig, string tenantSipDomain)
    {
        var config = VoiceEscalationRules.Read(nodeConfig);
        return new VoiceEscalationSettingsDto
        {
            Enabled = config.Enabled,
            Rules = config.Rules.Select(rule => new VoiceEscalationRuleSettingsDto
            {
                Id = rule.Id,
                Type = rule.Destination.Type,
                Label = rule.Label,
                Condition = rule.Condition,
                Phone = ReadPhoneDestination(rule.Destination),
                Sip = ReadSipDestination(rule.Destination, tenantSipDomain),
                FallbackDestination = rule.FallbackDestination is null
                    ? null
                    : new VoiceEscalationDestinationSettingsDto
                    {
                        Type = rule.FallbackDestination.Type,
                        Phone = ReadPhoneDestination(rule.FallbackDestination),
                        Sip = ReadSipDestination(rule.FallbackDestination, tenantSipDomain),
                    },
            }).ToList(),
            Fallback = config.Fallback,
            FallbackMessage = config.FallbackMessage,
        };
    }

    private static VoicePhoneDestinationSettingsDto? ReadPhoneDestination(
        VoiceEscalationDestinationConfig destination) =>
        string.Equals(destination.Type, "phone", StringComparison.OrdinalIgnoreCase)
            ? new VoicePhoneDestinationSettingsDto { Number = destination.Number ?? string.Empty }
            : null;

    private static VoiceSipDestinationSettingsDto? ReadSipDestination(
        VoiceEscalationDestinationConfig destination,
        string tenantSipDomain)
    {
        if (!string.Equals(destination.Type, "sip", StringComparison.OrdinalIgnoreCase))
            return null;

        var domain = string.IsNullOrWhiteSpace(destination.SipDomain)
            ? tenantSipDomain
            : destination.SipDomain.Trim();

        // IMPORTANT NOTE: a SIP target with no resolvable domain still travels so the
        // worker reports sip_not_configured instead of silently dropping the rule.
        SipDestinationHelper.TryComposeCallTo(
            destination.SipTargetType,
            destination.SipTargetValue,
            domain,
            out var sipCallTo,
            out _);

        return new VoiceSipDestinationSettingsDto
        {
            SipCallTo = sipCallTo,
            Dtmf = string.IsNullOrWhiteSpace(destination.Dtmf) ? null : destination.Dtmf,
        };
    }

    /// <summary>
    /// Creates one manager's delegation settings from its published Voice AI node configuration.
    /// </summary>
    public static VoiceManagerAgentSettingsDto CreateManager(
        Guid flowVersionId,
        Guid flowId,
        string? agentName,
        JsonObject nodeConfig)
    {
        var variables = ReadVariables(nodeConfig);

        return new VoiceManagerAgentSettingsDto
        {
            FlowVersionId = flowVersionId,
            FlowId = flowId,
            AgentName = agentName ?? string.Empty,
            EngineMode = ReadManagerEngineMode(nodeConfig),
            Llm = ReadManagerModel(nodeConfig, VoiceAgentGraphHelpers.PipelineLlmKey),
            Stt = ReadManagerModel(nodeConfig, VoiceAgentGraphHelpers.PipelineSpeechToTextKey),
            Tts = ReadManagerModel(nodeConfig, VoiceAgentGraphHelpers.PipelineTextToSpeechKey),
            Realtime = ReadManagerModel(nodeConfig, VoiceAgentGraphHelpers.RealtimeVoiceKey),
            TtsVoice = ReadManagerOutput(nodeConfig, VoiceAgentGraphHelpers.PipelineVoiceKey),
            Persona = ReadPersona(nodeConfig, variables),
            SpokenStyleGuidance = SpokenStyleGuidance,
            Tools = ReadTools(GetArray(nodeConfig, VoiceAgentGraphHelpers.ToolsConfigKey)),
            KnowledgeBase = ReadKnowledgeBase(GetObject(nodeConfig, VoiceAgentGraphHelpers.KnowledgeBaseConfigKey)),
            Skills = ReadStringArray(GetObject(nodeConfig, VoiceAgentGraphHelpers.SkillsConfigKey), "skills"),
            Memory = ReadMemory(GetObject(nodeConfig, VoiceAgentGraphHelpers.MemoryConfigKey)),
            Variables = variables,
            Pronunciations = ReadPronunciations(nodeConfig),
        };
    }

    /// <summary>
    /// Overlays one manager's identity, engine, and answer surface on the primary
    /// agent's call-scoped settings. Model and voice fields merge per field so a
    /// temperature-only override keeps the primary provider and model.
    /// </summary>
    public static VoiceAgentSettingsDto CreateEffective(
        VoiceAgentSettingsDto primary,
        VoiceManagerAgentSettingsDto manager)
    {
        return new VoiceAgentSettingsDto
        {
            FlowVersionId = manager.FlowVersionId,
            FlowId = manager.FlowId,
            AgentName = manager.AgentName,
            EngineMode = manager.EngineMode ?? primary.EngineMode,
            PreemptiveGeneration = primary.PreemptiveGeneration,
            CallRecording = primary.CallRecording,
            CallRecordingConsentRequired = primary.CallRecordingConsentRequired,
            TenantContainer = primary.TenantContainer,
            NoiseCancellation = primary.NoiseCancellation,
            FirstSpeaker = primary.FirstSpeaker,
            Introduction = null,
            Llm = MergeModel(primary.Llm, manager.Llm),
            Stt = MergeModel(primary.Stt, manager.Stt),
            Tts = MergeModel(primary.Tts, manager.Tts),
            Realtime = MergeModel(primary.Realtime, manager.Realtime),
            TtsVoice = MergeOutput(primary.TtsVoice, manager.TtsVoice),
            Persona = manager.Persona,
            SpokenStyleGuidance = manager.SpokenStyleGuidance,
            Tools = manager.Tools,
            KnowledgeBase = manager.KnowledgeBase,
            Skills = manager.Skills,
            Memory = manager.Memory,
            Variables = manager.Variables,
            Pronunciations = manager.Pronunciations,
            SoundEffects = primary.SoundEffects,
            Escalation = primary.Escalation,
            Redaction = primary.Redaction,
        };
    }

    private static VoiceModelSettingsDto MergeModel(VoiceModelSettingsDto primary, VoiceModelSettingsDto? manager)
    {
        if (manager is null)
            return primary;

        return new VoiceModelSettingsDto
        {
            Provider = string.IsNullOrWhiteSpace(manager.Provider) ? primary.Provider : manager.Provider,
            Model = string.IsNullOrWhiteSpace(manager.Model) ? primary.Model : manager.Model,
            CredentialName = string.IsNullOrWhiteSpace(manager.CredentialName) ? primary.CredentialName : manager.CredentialName,
            Temperature = manager.Temperature == 1 && primary.Temperature != 1 &&
                string.IsNullOrWhiteSpace(manager.Provider) && string.IsNullOrWhiteSpace(manager.Model)
                ? primary.Temperature
                : manager.Temperature,
            TopP = manager.TopP == 1 && primary.TopP != 1 &&
                string.IsNullOrWhiteSpace(manager.Provider) && string.IsNullOrWhiteSpace(manager.Model)
                ? primary.TopP
                : manager.TopP,
            MaxOutputTokens = manager.MaxOutputTokens ?? primary.MaxOutputTokens,
            ReasoningEffort = string.IsNullOrWhiteSpace(manager.ReasoningEffort) ? primary.ReasoningEffort : manager.ReasoningEffort,
            ThinkingBudget = manager.ThinkingBudget ?? primary.ThinkingBudget,
        };
    }

    private static VoiceOutputSettingsDto MergeOutput(VoiceOutputSettingsDto primary, VoiceOutputSettingsDto? manager)
    {
        if (manager is null)
            return primary;

        return new VoiceOutputSettingsDto
        {
            Language = string.IsNullOrWhiteSpace(manager.Language) ? primary.Language : manager.Language,
            Voice = string.IsNullOrWhiteSpace(manager.Voice) ? primary.Voice : manager.Voice,
            Speed = manager.Speed == 1 && primary.Speed != 1 && string.IsNullOrWhiteSpace(manager.Voice)
                ? primary.Speed
                : manager.Speed,
        };
    }

    private static string? ReadManagerEngineMode(JsonObject nodeConfig)
    {
        var value = GetString(nodeConfig, VoiceAgentGraphHelpers.EngineModeKey);
        return string.IsNullOrWhiteSpace(value) ? null : NormalizeEngineMode(value);
    }

    private static VoiceModelSettingsDto? ReadManagerModel(JsonObject nodeConfig, string key)
    {
        var config = GetObject(nodeConfig, key);
        if (config is null)
            return null;

        if (string.IsNullOrWhiteSpace(GetString(config, "provider")) &&
            string.IsNullOrWhiteSpace(GetString(config, "model")) &&
            string.IsNullOrWhiteSpace(CredentialReferenceUtil.Resolve(config)) &&
            GetInt(config, "thinkingBudget") is null &&
            GetInt(config, "thinking_budget") is null &&
            IsDefaultOrMissingDouble(config, "temperature") &&
            IsDefaultOrMissingDouble(config, "top_p") &&
            GetInt(config, "max_output_tokens") is null)
            return null;

        return ReadModel(config);
    }

    private static bool IsDefaultOrMissingDouble(JsonObject config, string key)
    {
        var value = GetDouble(config, key);
        return value is null || value == 1;
    }

    private static VoiceOutputSettingsDto? ReadManagerOutput(JsonObject nodeConfig, string key)
    {
        var config = GetObject(nodeConfig, key);
        if (config is null || string.IsNullOrWhiteSpace(GetString(config, "voice")))
            return null;

        return ReadOutput(config);
    }

    /// <summary>Builds the identity of one resolved agent at its delegation depth.</summary>
    public static VoiceAgentIdentityDto CreateIdentity(VoiceAgentSettingsDto settings, int depth) => new()
    {
        Id = settings.FlowId,
        Name = settings.AgentName,
        VersionId = settings.FlowVersionId,
        Role = depth == 0 ? "primary" : "manager",
        Depth = depth,
    };

    private static VoicePersonaSettingsDto ReadPersona(
        JsonObject nodeConfig,
        IReadOnlyDictionary<string, string> variables)
    {
        var goal = ResolveVariables(nodeConfig, GetString(nodeConfig, VoiceAgentGraphHelpers.GoalKey), variables);
        var role = ResolveVariables(nodeConfig, GetString(nodeConfig, VoiceAgentGraphHelpers.RoleKey), variables);
        var instructions = ResolveVariables(nodeConfig, GetString(nodeConfig, VoiceAgentGraphHelpers.InstructionsKey), variables);

        return new VoicePersonaSettingsDto
        {
            Goal = goal,
            Role = role,
            Instructions = instructions,
            SystemPrompt = ComposeSystemPrompt(goal, role, instructions),
        };
    }

    private static string NormalizeFirstSpeaker(string? value) =>
        string.Equals(value?.Trim(), "ai", StringComparison.OrdinalIgnoreCase) ? "ai" : "human";

    private static string NormalizeEngineMode(string? value) =>
        string.IsNullOrWhiteSpace(value) ? "pipeline" : value.Trim().ToLowerInvariant();

    private static string ComposeSystemPrompt(string? goal, string? role, string? instructions)
    {
        var sections = new List<string>();
        if (!string.IsNullOrWhiteSpace(goal))
            sections.Add($"Goal:\n{goal.Trim()}");
        if (!string.IsNullOrWhiteSpace(role))
            sections.Add($"Role:\n{role.Trim()}");
        if (!string.IsNullOrWhiteSpace(instructions))
            sections.Add($"Instructions:\n{instructions.Trim()}");

        sections.Add(SpokenStyleGuidance);
        return string.Join("\n\n", sections);
    }

    private static Dictionary<string, string> ReadVariables(
        JsonObject nodeConfig,
        IReadOnlyDictionary<string, string>? overrides = null)
    {
        var variables = new Dictionary<string, string>(StringComparer.Ordinal);
        if (GetBool(nodeConfig, VoiceAgentGraphHelpers.VariablesEnabledKey) == false)
            return variables;

        var values = GetObject(nodeConfig, VoiceAgentGraphHelpers.VariablesKey);
        if (values is null)
            return variables;

        foreach (var pair in values)
        {
            if (pair.Value is not null)
                variables[pair.Key] = GetStringValue(pair.Value) ?? string.Empty;
        }

        if (overrides is not null)
        {
            // IMPORTANT NOTE: only declared variables are overlaid, so a host value can
            // never add a placeholder the agent did not configure.
            foreach (var pair in overrides)
            {
                if (variables.ContainsKey(pair.Key) && pair.Value is not null)
                    variables[pair.Key] = pair.Value;
            }
        }

        return variables;
    }

    private static string? ResolveVariables(
        JsonObject nodeConfig,
        string? text,
        IReadOnlyDictionary<string, string> variables)
    {
        if (string.IsNullOrEmpty(text) || variables.Count == 0)
            return text;

        return VoiceVariablePattern.Replace(text, match =>
            variables.TryGetValue(match.Groups[1].Value, out var value) ? value : match.Value);
    }

    private static VoiceModelSettingsDto ReadModel(JsonObject? config)
    {
        return new VoiceModelSettingsDto
        {
            Provider = GetString(config, "provider"),
            Model = GetString(config, "model"),
            CredentialName = CredentialReferenceUtil.Resolve(config),
            Temperature = GetDouble(config, "temperature") ?? 1,
            TopP = GetDouble(config, "top_p") ?? 1,
            MaxOutputTokens = GetInt(config, "max_output_tokens"),
            ReasoningEffort = GetString(config, "reasoning_effort"),
            ThinkingBudget = GetInt(config, "thinkingBudget") ?? GetInt(config, "thinking_budget"),
        };
    }

    private static VoiceOutputSettingsDto ReadOutput(JsonObject? config)
    {
        return new VoiceOutputSettingsDto
        {
            Language = GetString(config, "language"),
            Voice = GetString(config, "voice"),
            Speed = GetDouble(config, "speed") ?? 1,
        };
    }

    private static List<VoiceToolSettingsDto> ReadTools(JsonArray? config)
    {
        var tools = new List<VoiceToolSettingsDto>();
        if (config is null)
            return tools;

        foreach (var item in config)
        {
            if (item is not JsonObject tool)
                continue;

            var toolName = GetString(tool, "tool");
            if (string.IsNullOrWhiteSpace(toolName))
                continue;

            var actions = new List<VoiceToolActionSettingsDto>();
            if (GetArray(tool, "actions") is JsonArray actionArray)
            {
                foreach (var action in actionArray.OfType<JsonObject>())
                {
                    var actionName = GetString(action, "action");
                    if (string.IsNullOrWhiteSpace(actionName))
                        continue;

                    actions.Add(new VoiceToolActionSettingsDto
                    {
                        Action = actionName,
                        Approval = GetString(action, "approval") ?? "auto",
                    });
                }
            }

            tools.Add(new VoiceToolSettingsDto
            {
                Tool = toolName,
                CredentialName = CredentialReferenceUtil.Resolve(tool),
                Actions = actions,
            });
        }

        return tools;
    }

    private static VoiceKnowledgeBaseSettingsDto ReadKnowledgeBase(JsonObject? config)
    {
        var names = config is null ? [] : ReadStringArray(config, "knowledgeBase");
        return new VoiceKnowledgeBaseSettingsDto
        {
            Names = names,
            TopK = names.Count > 0 ? GetInt(config, "numberOfChunks") ?? 5 : 5,
            SourceThreshold = names.Count > 0 ? GetDouble(config, "sourceThreshold") : null,
        };
    }

    private static VoiceMemorySettingsDto ReadMemory(JsonObject? config) => new()
    {
        Provider = GetString(config, "memoryProvider"),
        MaxShortTermTurns = GetInt(config, "maxDataStored"),
    };

    private static List<string> ReadStringArray(JsonObject? config, string key)
    {
        if (GetArray(config, key) is not JsonArray values)
            return [];

        return values
            .Where(value => value is not null)
            .Select(value => value!.ToString())
            .Where(value => !string.IsNullOrWhiteSpace(value))
            .ToList();
    }

    private static List<VoicePronunciationSettingsDto> ReadPronunciations(JsonObject nodeConfig)
    {
        if (GetBool(nodeConfig, VoiceAgentGraphHelpers.PronunciationEnabledKey) != true ||
            GetArray(nodeConfig, VoiceAgentGraphHelpers.PronunciationKey) is not JsonArray values)
            return [];

        return values
            .OfType<JsonObject>()
            .Select(value => new VoicePronunciationSettingsDto
            {
                Term = GetString(value, "term")?.Trim() ?? string.Empty,
                Pronunciation = GetString(value, "pronunciation")?.Trim() ?? string.Empty,
            })
            .Where(value => value.Term.Length > 0 && value.Pronunciation.Length > 0)
            .ToList();
    }

    private static VoiceRedactionSettings ReadRedaction(JsonObject nodeConfig) =>
        VoiceAgentGraphHelpers.ReadRedactionSettings(nodeConfig);

    private static VoiceSoundEffectsSettingsDto? ReadSoundEffects(JsonObject nodeConfig)
    {
        var masterOn = GetBool(nodeConfig, VoiceAgentGraphHelpers.SfxEnabledKey) == true;
        var cueUrl = GetString(nodeConfig, VoiceAgentGraphHelpers.SfxToolCallCueUrlKey);
        var ambienceUrl = GetString(nodeConfig, VoiceAgentGraphHelpers.SfxAmbienceUrlKey);
        var cueOn = GetBool(nodeConfig, VoiceAgentGraphHelpers.SfxToolCallCueEnabledKey) ?? !string.IsNullOrWhiteSpace(cueUrl);
        var ambienceOn = GetBool(nodeConfig, VoiceAgentGraphHelpers.SfxAmbienceEnabledKey) ?? !string.IsNullOrWhiteSpace(ambienceUrl);

        if (!masterOn && string.IsNullOrWhiteSpace(cueUrl) && string.IsNullOrWhiteSpace(ambienceUrl))
            return null;

        return new VoiceSoundEffectsSettingsDto
        {
            Enabled = masterOn,
            ToolCallCueUrl = masterOn && cueOn ? cueUrl : null,
            AmbienceUrl = masterOn && ambienceOn ? ambienceUrl : null,
        };
    }

    private static JsonObject? GetObject(JsonNode? node, string key) =>
        node is JsonObject obj && obj.TryGetPropertyValue(key, out var value) && value is JsonObject nested
            ? nested
            : null;

    private static JsonArray? GetArray(JsonNode? node, string key) =>
        node is JsonObject obj && obj.TryGetPropertyValue(key, out var value) && value is JsonArray array
            ? array
            : null;

    private static string? GetString(JsonNode? node, string key) =>
        node is JsonObject obj && obj.TryGetPropertyValue(key, out var value)
            ? GetStringValue(value)
            : null;

    private static string? GetStringValue(JsonNode? value)
    {
        if (value is null)
            return null;

        if (value is JsonValue jsonValue && jsonValue.TryGetValue<string>(out var stringValue))
            return stringValue;

        return value.ToString();
    }

    private static bool? GetBool(JsonNode? node, string key)
    {
        var value = node is JsonObject obj && obj.TryGetPropertyValue(key, out var property) ? property : null;
        if (value is JsonValue jsonValue && jsonValue.TryGetValue<bool>(out var booleanValue))
            return booleanValue;

        return bool.TryParse(GetStringValue(value), out var parsed) ? parsed : null;
    }

    private static int? GetInt(JsonNode? node, string key) =>
        int.TryParse(GetString(node, key), NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)
            ? value
            : null;

    private static double? GetDouble(JsonNode? node, string key) =>
        double.TryParse(GetString(node, key), NumberStyles.Float, CultureInfo.InvariantCulture, out var value)
            ? value
            : null;
}
