namespace WorkspaceAPIs.DTOs;

/// <summary>
/// The effective Dictation settings for Home chat: whether the Dictate button is shown
/// and the speech-to-text model the request is sent with.
/// </summary>
public class TenantDictationSettingsDto
{
    /// <summary>
    /// Gets or sets a value indicating whether Home chat shows Dictate.
    /// </summary>
    public bool Enabled { get; set; }

    /// <summary>
    /// Gets or sets the provider type of the effective speech-to-text model.
    /// </summary>
    public LLMProviderTypesEnum ProviderType { get; set; }

    /// <summary>
    /// Gets or sets the LiteLLM provider name the speech request is sent to.
    /// </summary>
    public string Provider { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the normalized identifier of the effective speech-to-text model.
    /// </summary>
    public string ModelId { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the name of the active vault credential the request is sent with.
    /// Null when the request runs on platform credits.
    /// </summary>
    public string? CredentialName { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether the effective model runs on platform credits.
    /// </summary>
    public bool UsesPlatformCredits { get; set; }

    /// <summary>
    /// Gets or sets the provider type of the saved Dictation choice, even when it is not in effect.
    /// </summary>
    public LLMProviderTypesEnum? SavedProviderType { get; set; }

    /// <summary>
    /// Gets or sets the normalized identifier of the saved Dictation model, even when it is not in effect.
    /// </summary>
    public string? SavedModelId { get; set; }

    /// <summary>
    /// Gets or sets whether the saved Dictation choice uses the platform model on platform credits.
    /// </summary>
    public bool? SavedUsesPlatformCredits { get; set; }

    /// <summary>
    /// Gets or sets whether a saved Dictation choice is in effect. Null when no choice is saved.
    /// </summary>
    public bool? SavedChoiceInEffect { get; set; }

    /// <summary>
    /// Gets or sets why a saved Dictation choice is not in effect, when it has fallen back.
    /// </summary>
    public string? Warning { get; set; }
}
