namespace WorkspaceAPIs.Features.VoiceWidget.DTOs;

/// <summary>
/// Request from an embedded widget page to start one anonymous voice session.
/// </summary>
public sealed class WidgetVoiceSessionRequestDto
{
    /// <summary>The host-page variable values supplied for this visitor.</summary>
    [JsonPropertyName("variables")]
    public Dictionary<string, string>? Variables { get; init; }
}
