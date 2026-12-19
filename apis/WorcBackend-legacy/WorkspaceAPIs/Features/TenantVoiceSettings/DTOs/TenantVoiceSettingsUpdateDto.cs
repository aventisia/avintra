namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A tenant admin's update to the workspace's Home chat voice settings.
/// The server resolves credentials from the chosen models' provider configurations.
/// </summary>
public class TenantVoiceSettingsUpdateDto
{
    /// <summary>
    /// Gets or sets the Dictation settings to save.
    /// </summary>
    public TenantDictationSettingsUpdateDto? Dictation { get; set; }

    /// <summary>
    /// Gets or sets the Read aloud settings to save.
    /// </summary>
    public TenantReadAloudSettingsUpdateDto? ReadAloud { get; set; }
}
