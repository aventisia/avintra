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

    /// <summary>Gets or sets whether AI-detected data is replaced in saved transcripts, chat history, and webhook payloads.</summary>
    [JsonPropertyName("transcriptEnabled")]
    public bool TranscriptEnabled { get; set; } = true;

    /// <summary>Gets or sets whether AI-detected speech is muted in the stored recording after the call ends.</summary>
    [JsonPropertyName("recordingEnabled")]
    public bool RecordingEnabled { get; set; } = true;

    /// <summary>Gets or sets recording replacement: silence or beep.</summary>
    [JsonPropertyName("recordingReplacement")]
    public string RecordingReplacement { get; set; } = "silence";

    /// <summary>Gets or sets the user-defined categories. An empty list protects nothing.</summary>
    [JsonPropertyName("categories")]
    public List<VoiceRedactionCategory> Categories { get; set; } = [];

    /// <summary>Gets or sets the model that detects the configured personal-data categories.</summary>
    [JsonPropertyName("ai")]
    public VoiceRedactionAiSettings? Ai { get; set; } = new();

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
            Ai = new VoiceRedactionAiSettings
            {
                Provider = NormalizeOptional(settings.Ai?.Provider),
                Model = NormalizeOptional(settings.Ai?.Model),
                CredentialName = NormalizeCredential(settings.Ai?.CredentialName),
            },
        };
    }

    private static string? NormalizeOptional(string? value) =>
        string.IsNullOrWhiteSpace(value) ? null : value.Trim();

    // IMPORTANT NOTE: an all-zero GUID is how the flow builder clears a credential reference.
    private static string? NormalizeCredential(string? value) =>
        string.IsNullOrWhiteSpace(value) || value.Trim() == "00000000-0000-0000-0000-000000000000"
            ? null
            : value.Trim();
}

/// <summary>
/// The model used to detect the configured personal-data categories in saved transcripts.
/// </summary>
public sealed class VoiceRedactionAiSettings
{
    /// <summary>Gets or sets the model provider name.</summary>
    [JsonPropertyName("provider")]
    public string? Provider { get; set; }

    /// <summary>Gets or sets the model name.</summary>
    [JsonPropertyName("model")]
    public string? Model { get; set; }

    /// <summary>Gets or sets the credential reference name; empty uses platform credentials.</summary>
    [JsonPropertyName("credentialName")]
    public string? CredentialName { get; set; }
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
