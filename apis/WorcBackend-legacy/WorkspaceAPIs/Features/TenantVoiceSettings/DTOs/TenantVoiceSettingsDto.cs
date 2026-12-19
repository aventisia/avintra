namespace WorkspaceAPIs.DTOs;

/// <summary>
/// The Home chat voice settings that apply to the current workspace member.
/// Carries no credential keys, credential identifiers or provider URLs.
/// </summary>
public class TenantVoiceSettingsDto
{
    /// <summary>
    /// Gets or sets the effective Dictation settings.
    /// </summary>
    public TenantDictationSettingsDto Dictation { get; set; } = new();

    /// <summary>
    /// Gets or sets the effective Read aloud settings.
    /// </summary>
    public TenantReadAloudSettingsDto ReadAloud { get; set; } = new();
}
