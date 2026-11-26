namespace WorkspaceAPIs.Entities;

/// <summary>
/// Per-agent policy for redacting personal data from voice transcripts and webhook payloads.
/// </summary>
public sealed class VoiceRedactionSettings
{
    /// <summary>
    /// The category identifiers the redaction engine supports.
    /// </summary>
    public static readonly IReadOnlyList<string> SupportedCategories =
        ["email", "phone", "credit_card", "ssn", "iban"];

    /// <summary>
    /// Gets or sets a value indicating whether personal data is redacted before voice data is persisted or delivered. Enabled by default.
    /// </summary>
    public bool Enabled { get; set; } = true;

    /// <summary>
    /// Gets or sets the category identifiers to redact. An absent or empty list redacts every supported category.
    /// </summary>
    public List<string> Categories { get; set; } = [.. SupportedCategories];

    /// <summary>
    /// Returns the policy to apply, replacing an absent or unsupported category list with every supported category.
    /// </summary>
    public static VoiceRedactionSettings Effective(VoiceRedactionSettings? settings)
    {
        if (settings is null)
            return new VoiceRedactionSettings();

        var categories = settings.Categories?
            .Where(category => !string.IsNullOrWhiteSpace(category))
            .Select(category => category.Trim().ToLowerInvariant())
            .Where(category => SupportedCategories.Contains(category))
            .Distinct()
            .ToList() ?? [];

        return new VoiceRedactionSettings
        {
            Enabled = settings.Enabled,
            Categories = categories.Count > 0 ? categories : [.. SupportedCategories],
        };
    }
}
