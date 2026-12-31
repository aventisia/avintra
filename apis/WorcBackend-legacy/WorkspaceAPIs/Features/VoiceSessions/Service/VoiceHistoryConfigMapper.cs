using JsonException = System.Text.Json.JsonException;
using JsonSerializer = System.Text.Json.JsonSerializer;
using WorkspaceAPIs.Features.VoiceSessions.DTOs;

namespace WorkspaceAPIs.Features.VoiceSessions.Service;

/// <summary>
/// Builds display-safe voice-history snapshots from resolved settings.
/// </summary>
public static class VoiceHistoryConfigMapper
{
    private static readonly JsonSerializerOptions CarrierJsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
    };

    private static readonly TimeSpan AnalysisPendingLimit = TimeSpan.FromMinutes(10);

    /// <summary>
    /// Maps resolved settings to the allowlisted history snapshot.
    /// </summary>
    public static VoiceHistoryConfigDto FromSettings(VoiceAgentSettingsDto settings)
    {
        return new VoiceHistoryConfigDto
        {
            SchemaVersion = VoiceHistoryMetadata.SchemaVersion,
            AgentName = settings.AgentName,
            FlowId = settings.FlowId,
            FlowVersionId = settings.FlowVersionId,
            EngineMode = settings.EngineMode,
            FirstSpeaker = settings.FirstSpeaker,
            HasIntroduction = !string.IsNullOrWhiteSpace(settings.Introduction),
            PreemptiveGeneration = settings.PreemptiveGeneration,
            CallRecording = settings.CallRecording,
            CallRecordingConsentRequired = settings.CallRecordingConsentRequired,
            NoiseCancellation = settings.NoiseCancellation,
            Llm = FromModel(settings.Llm),
            Stt = FromModel(settings.Stt),
            Tts = FromModel(settings.Tts),
            Realtime = FromModel(settings.Realtime),
            TtsVoice = settings.TtsVoice is null
                ? new VoiceHistoryVoiceDto()
                : new VoiceHistoryVoiceDto
                {
                    Language = settings.TtsVoice.Language,
                    Voice = settings.TtsVoice.Voice,
                    Speed = settings.TtsVoice.Speed,
                },
            Tools = (settings.Tools ?? []).Select(tool => new VoiceHistoryToolDto
            {
                Tool = tool?.Tool,
                Actions = (tool?.Actions ?? []).Select(action => new VoiceHistoryToolActionDto
                {
                    Action = action?.Action,
                    Approval = action?.Approval ?? "auto",
                }).ToList(),
                Queues = tool?.Queues?.ToList() ?? [],
            }).ToList(),
            KnowledgeBase = new VoiceHistoryKnowledgeBaseDto
            {
                Names = settings.KnowledgeBase?.Names?.ToList() ?? [],
                TopK = settings.KnowledgeBase?.TopK ?? 5,
                SourceThreshold = settings.KnowledgeBase?.SourceThreshold,
            },
            Skills = settings.Skills?.ToList() ?? [],
            MaxShortTermTurns = settings.Memory?.MaxShortTermTurns,
            ManagerChain = (settings.ManagerChain ?? []).Select(manager => new VoiceHistoryManagerDto
            {
                FlowVersionId = manager?.FlowVersionId ?? Guid.Empty,
                FlowId = manager?.FlowId ?? Guid.Empty,
                AgentName = manager?.AgentName ?? string.Empty,
                EngineMode = manager?.EngineMode,
                Llm = manager?.Llm is null ? null : FromModel(manager.Llm),
                TtsVoice = manager?.TtsVoice is null
                    ? null
                    : new VoiceHistoryVoiceDto
                    {
                        Language = manager.TtsVoice.Language,
                        Voice = manager.TtsVoice.Voice,
                        Speed = manager.TtsVoice.Speed,
                    },
            }).ToList(),
            Escalation = new VoiceHistoryEscalationDto
            {
                Enabled = settings.Escalation?.Enabled ?? false,
                Fallback = settings.Escalation?.Fallback ?? "reprompt",
                HasFallbackMessage = !string.IsNullOrWhiteSpace(settings.Escalation?.FallbackMessage),
                Rules = (settings.Escalation?.Rules ?? []).Select(rule => new VoiceHistoryEscalationRuleDto
                {
                    Id = rule?.Id ?? string.Empty,
                    Type = rule?.Type ?? string.Empty,
                    Label = rule?.Label ?? string.Empty,
                }).ToList(),
            },
            Redaction = new VoiceHistoryRedactionDto
            {
                Enabled = settings.Redaction?.Enabled ?? false,
                Categories = ReadRedactionCategories(settings.Redaction),
            },
            Analysis = new VoiceHistoryAnalysisConfigDto
            {
                Enabled = settings.Analysis?.Enabled ?? false,
                Model = new VoiceHistoryModelDto
                {
                    Provider = settings.Analysis?.Provider,
                    Model = settings.Analysis?.Model,
                },
            },
        };
    }

    /// <summary>
    /// Serializes the snapshot to a config object for carrier storage.
    /// </summary>
    public static JsonObject ToConfigObject(VoiceHistoryConfigDto config)
    {
        var node = JsonSerializer.SerializeToNode(config);
        return node as JsonObject ?? new JsonObject { ["schemaVersion"] = VoiceHistoryMetadata.SchemaVersion };
    }

    /// <summary>
    /// Reads the recorded session envelope from a carrier row.
    /// </summary>
    public static VoiceHistorySessionDto? FromCarrier(JsonDocument? metadata)
    {
        if (metadata is null)
            return null;

        VoiceHistoryConfigDto? config = null;
        var configElement = VoiceHistoryMetadata.ReadConfig(metadata);
        if (configElement.HasValue)
        {
            try
            {
                config = JsonSerializer.Deserialize<VoiceHistoryConfigDto>(
                    configElement.Value.GetRawText(),
                    CarrierJsonOptions);
            }
            catch (JsonException)
            {
                config = null;
            }
        }

        return new VoiceHistorySessionDto
        {
            SchemaVersion = VoiceHistoryMetadata.SchemaVersion,
            Recorded = true,
            Mode = VoiceHistoryMetadata.ReadMode(metadata) ?? VoiceHistoryMetadata.ModeNotRecorded,
            Config = config,
        };
    }

    /// <summary>Reads how the call ended from the carrier metadata, or null when it was not recorded.</summary>
    public static VoiceHistoryEndDto? ReadEnd(JsonDocument? metadata) =>
        ReadSection<VoiceHistoryEndDto>(metadata, "end");

    /// <summary>Reads the call's AI analysis from the carrier metadata, or null when the call has none.</summary>
    public static VoiceHistoryAnalysisDto? ReadAnalysis(JsonDocument? metadata)
    {
        var analysis = ReadSection<VoiceHistoryAnalysisDto>(metadata, "analysis");

        // IMPORTANT NOTE: a worker that stops mid-analysis leaves the pending marker behind,
        // so an old one reads as failed instead of keeping the page waiting forever.
        return analysis?.Status == VoiceHistoryAnalysisDto.Pending
            && DateTimeOffset.UtcNow - analysis.StartedAt > AnalysisPendingLimit
                ? new VoiceHistoryAnalysisDto { Status = VoiceHistoryAnalysisDto.Failed, Reason = "analysis_failed" }
                : analysis;
    }

    private static T? ReadSection<T>(JsonDocument? metadata, string key) where T : class
    {
        if (!VoiceHistoryMetadata.IsInternal(metadata)
            || !metadata!.RootElement.GetProperty(VoiceHistoryMetadata.Key).TryGetProperty(key, out var section)
            || section.ValueKind != JsonValueKind.Object)
            return null;

        try
        {
            return JsonSerializer.Deserialize<T>(section.GetRawText(), CarrierJsonOptions);
        }
        catch (JsonException)
        {
            return null;
        }
    }

    private static VoiceHistoryModelDto FromModel(VoiceModelSettingsDto? model)
    {
        if (model is null)
            return new VoiceHistoryModelDto();

        return new VoiceHistoryModelDto
        {
            Provider = model.Provider,
            Model = model.Model,
            MaxOutputTokens = model.MaxOutputTokens,
            ReasoningEffort = model.ReasoningEffort,
        };
    }

    private static List<string> ReadRedactionCategories(VoiceRedactionSettings? redaction)
    {
        var categories = new List<string>();
        if (redaction?.Categories is null)
            return categories;
        foreach (var category in redaction.Categories)
        {
            var name = category?.Name;
            if (!string.IsNullOrWhiteSpace(name))
                categories.Add(name.Trim());
        }

        return categories;
    }
}
