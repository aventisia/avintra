namespace WorkspaceAPIs.Features.VoiceSessions;

/// <summary>
/// Metadata contract for the voice-history carrier and annotations.
/// </summary>
public static class VoiceHistoryMetadata
{
    /// <summary>The metadata object key.</summary>
    public const string Key = "voice_history";

    /// <summary>The current schema version.</summary>
    public const int SchemaVersion = 1;

    /// <summary>The session carrier kind.</summary>
    public const string KindSession = "session";

    /// <summary>The per-row annotations kind.</summary>
    public const string KindAnnotations = "annotations";

    /// <summary>Test mode value.</summary>
    public const string ModeTest = "test";

    /// <summary>Live mode value.</summary>
    public const string ModeLive = "live";

    /// <summary>Mode value when no carrier was recorded.</summary>
    public const string ModeNotRecorded = "not_recorded";

    /// <summary>
    /// Builds the internal session carrier metadata for a new voice conversation.
    /// </summary>
    public static JsonDocument BuildSessionMetadata(string mode, JsonObject? config)
    {
        var normalizedMode = string.Equals(mode, ModeLive, StringComparison.OrdinalIgnoreCase)
            ? ModeLive
            : ModeTest;
        var payload = new JsonObject
        {
            [Key] = new JsonObject
            {
                ["schemaVersion"] = SchemaVersion,
                ["kind"] = KindSession,
                ["internal"] = true,
                ["mode"] = normalizedMode,
                ["recordedAt"] = DateTimeOffset.UtcNow.ToString("O"),
                ["config"] = config ?? new JsonObject
                {
                    ["schemaVersion"] = SchemaVersion,
                },
            },
        };
        return JsonDocument.Parse(payload.ToJsonString());
    }

    /// <summary>
    /// Checks whether a message row is the internal voice-history carrier.
    /// </summary>
    public static bool IsInternal(JsonDocument? metadata)
    {
        if (metadata is null)
            return false;
        if (!metadata.RootElement.TryGetProperty(Key, out var history))
            return false;
        if (history.ValueKind != JsonValueKind.Object)
            return false;
        return history.TryGetProperty("internal", out var internalProp)
            && internalProp.ValueKind == JsonValueKind.True;
    }

    /// <summary>
    /// Reads the recorded session mode from a carrier row.
    /// </summary>
    public static string? ReadMode(JsonDocument? metadata)
    {
        if (metadata is null)
            return null;
        if (!metadata.RootElement.TryGetProperty(Key, out var history))
            return null;
        if (history.ValueKind != JsonValueKind.Object)
            return null;
        if (!history.TryGetProperty("kind", out var kind)
            || kind.ValueKind != JsonValueKind.String
            || !string.Equals(kind.GetString(), KindSession, StringComparison.Ordinal))
            return null;
        if (!history.TryGetProperty("mode", out var mode) || mode.ValueKind != JsonValueKind.String)
            return null;
        var value = mode.GetString();
        return string.Equals(value, ModeLive, StringComparison.OrdinalIgnoreCase) ? ModeLive
            : string.Equals(value, ModeTest, StringComparison.OrdinalIgnoreCase) ? ModeTest
            : null;
    }

    /// <summary>
    /// Reads the sanitized config object from a carrier row.
    /// </summary>
    public static JsonElement? ReadConfig(JsonDocument? metadata)
    {
        if (metadata is null)
            return null;
        if (!metadata.RootElement.TryGetProperty(Key, out var history))
            return null;
        if (history.ValueKind != JsonValueKind.Object)
            return null;
        if (!history.TryGetProperty("config", out var config) || config.ValueKind != JsonValueKind.Object)
            return null;
        return config;
    }
}
