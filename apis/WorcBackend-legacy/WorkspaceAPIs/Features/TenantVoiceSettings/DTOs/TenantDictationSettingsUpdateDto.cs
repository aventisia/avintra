namespace WorkspaceAPIs.DTOs;

/// <summary>
/// The Dictation settings a tenant admin saves. Set <see cref="UsesPlatformCredits"/> to choose
/// the platform model; otherwise name an enabled speech-to-text model on a provider with a credential.
/// </summary>
public class TenantDictationSettingsUpdateDto
{
    /// <summary>
    /// Gets or sets a value indicating whether Home chat shows Dictate.
    /// </summary>
    public bool Enabled { get; set; } = true;

    /// <summary>
    /// Gets or sets a value indicating whether Dictation uses the platform model on platform credits.
    /// </summary>
    public bool UsesPlatformCredits { get; set; }

    /// <summary>
    /// Gets or sets the provider type of the chosen speech-to-text model.
    /// </summary>
    public LLMProviderTypesEnum? ProviderType { get; set; }

    /// <summary>
    /// Gets or sets the identifier of the chosen speech-to-text model.
    /// </summary>
    public string? ModelId { get; set; }
}
