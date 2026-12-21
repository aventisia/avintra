namespace WorkspaceAPIs.DTOs;

/// <summary>
/// The Read aloud settings a tenant admin saves. Leave the model empty to use the browser voice.
/// </summary>
public class TenantReadAloudSettingsUpdateDto
{
    /// <summary>
    /// Gets or sets a value indicating whether Home chat shows Read aloud.
    /// </summary>
    public bool Enabled { get; set; } = true;

    /// <summary>
    /// Gets or sets the provider type of the chosen text-to-speech model.
    /// </summary>
    public LLMProviderTypesEnum? ProviderType { get; set; }

    /// <summary>
    /// Gets or sets the identifier of the chosen text-to-speech model.
    /// </summary>
    public string? ModelId { get; set; }

    /// <summary>
    /// Gets or sets the optional provider voice identifier. Null uses the provider default voice.
    /// </summary>
    public string? VoiceId { get; set; }
}
