namespace WorkspaceAPIs.Features.VoiceSessions.DTOs;

/// <summary>
/// A short-lived download URL for one voice conversation recording.
/// </summary>
public sealed class VoiceRecordingDto
{
    /// <summary>The read-only recording URL.</summary>
    [JsonPropertyName("url")]
    public string Url { get; init; } = string.Empty;

    /// <summary>The URL lifetime in seconds.</summary>
    [JsonPropertyName("expiresIn")]
    public int ExpiresIn { get; init; }

    /// <summary>The recording redaction status.</summary>
    [JsonPropertyName("status")]
    public string? Status { get; init; }

    /// <summary>When the recorded audio began, in UTC; null for recordings made before this field existed.</summary>
    [JsonPropertyName("startedAt")]
    public DateTimeOffset? StartedAt { get; init; }
}
