namespace WorkspaceAPIs.Entities;

/// <summary>
/// Per-agent policy for protecting personal data in voice transcripts and stored recordings.
/// </summary>
public sealed class VoiceRedactionSettings
{
    /// <summary>The maximum number of categories one agent may define.</summary>
    public const int MaxCategories = 25;

    /// <summary>The maximum category-name length.</summary>
    public const int MaxNameLength = 40;

    /// <summary>The categories a pre-migration agent redacted when it saved an empty list.</summary>
    public static readonly IReadOnlyList<string> LegacyCategories =
        ["email", "phone", "credit_card", "ssn", "iban"];

    /// <summary>Gets or sets whether either redaction path is enabled; derived by <see cref="Effective"/>.</summary>
    [JsonPropertyName("enabled")]
    public bool Enabled { get; set; } = true;

    /// <summary>Gets or sets the redaction mode: mask, partial_mask, or remove.</summary>
    [JsonPropertyName("mode")]
    public string Mode { get; set; } = "mask";

    /// <summary>Gets or sets whether matching data is replaced in saved transcripts, chat history, and webhook payloads.</summary>
    [JsonPropertyName("transcriptEnabled")]
    public bool TranscriptEnabled { get; set; } = true;

    /// <summary>Gets or sets whether matching speech is muted in the stored recording after the call ends.</summary>
    [JsonPropertyName("recordingEnabled")]
    public bool RecordingEnabled { get; set; } = true;

    /// <summary>Gets or sets recording replacement: silence or beep.</summary>
    [JsonPropertyName("recordingReplacement")]
    public string RecordingReplacement { get; set; } = "silence";

    /// <summary>Gets or sets the user-defined categories. An empty list protects nothing.</summary>
    [JsonPropertyName("categories")]
    public List<VoiceRedactionCategory> Categories { get; set; } = [];

    /// <summary>
    /// Returns the policy to apply: invalid and duplicate names are dropped, categories beyond
    /// <see cref="MaxCategories"/> are ignored, and an empty list protects nothing.
    /// </summary>
    public static VoiceRedactionSettings Effective(VoiceRedactionSettings? settings)
    {
        if (settings is null)
            return new VoiceRedactionSettings();

        var categories = new List<VoiceRedactionCategory>();
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        foreach (var category in settings.Categories ?? [])
        {
            if (categories.Count >= MaxCategories)
                break;

            var name = category?.Name?.Trim();
            if (string.IsNullOrEmpty(name) || name.Length > MaxNameLength || !names.Add(name))
                continue;

            categories.Add(new VoiceRedactionCategory { Name = name });
        }

        var mode = (settings.Mode ?? "mask").Trim().ToLowerInvariant();
        if (mode is not ("mask" or "partial_mask" or "remove"))
            mode = "mask";
        var replacement = (settings.RecordingReplacement ?? "silence").Trim().ToLowerInvariant();
        if (replacement is not ("silence" or "beep"))
            replacement = "silence";

        return new VoiceRedactionSettings
        {
            Enabled = settings.TranscriptEnabled || settings.RecordingEnabled,
            Mode = mode,
            TranscriptEnabled = settings.TranscriptEnabled,
            RecordingEnabled = settings.RecordingEnabled,
            RecordingReplacement = replacement,
            Categories = categories,
        };
    }
}

/// <summary>
/// One user-defined personal-data category.
/// </summary>
public sealed class VoiceRedactionCategory
{
    /// <summary>The category name used in the redaction marker and audit.</summary>
    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;
}
