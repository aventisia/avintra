namespace WorkspaceAPIs.DTOs;

/// <summary>
/// The effective Read aloud settings for Home chat: whether the Read aloud button is shown
/// and the text-to-speech model Home uses, or the browser voice when no model is effective.
/// </summary>
public class TenantReadAloudSettingsDto
{
    /// <summary>
    /// Gets or sets a value indicating whether Home chat shows Read aloud.
    /// </summary>
    public bool Enabled { get; set; }

    /// <summary>
    /// Gets or sets the provider type of the effective text-to-speech model. Null for the browser voice.
    /// </summary>
    public LLMProviderTypesEnum? ProviderType { get; set; }

    /// <summary>
    /// Gets or sets the LiteLLM provider name the speech request is sent to. Null for the browser voice.
    /// </summary>
    public string? Provider { get; set; }

    /// <summary>
    /// Gets or sets the normalized identifier of the effective text-to-speech model. Null for the browser voice.
    /// </summary>
    public string? ModelId { get; set; }

    /// <summary>
    /// Gets or sets the name of the active vault credential the request is sent with. Null for the browser voice.
    /// </summary>
    public string? CredentialName { get; set; }

    /// <summary>
    /// Gets or sets the optional provider voice identifier. Null uses the provider default voice.
    /// </summary>
    public string? VoiceId { get; set; }

    /// <summary>
    /// Gets or sets the provider type of the saved Read aloud model, even when it is not in effect.
    /// </summary>
    public LLMProviderTypesEnum? SavedProviderType { get; set; }

    /// <summary>
    /// Gets or sets the normalized identifier of the saved Read aloud model, even when it is not in effect.
    /// </summary>
    public string? SavedModelId { get; set; }

    /// <summary>
    /// Gets or sets the saved Read aloud voice identifier, even when the saved model is not in effect.
    /// </summary>
    public string? SavedVoiceId { get; set; }

    /// <summary>
    /// Gets or sets whether a saved Read aloud model choice is in effect. Null when no model choice is saved.
    /// </summary>
    public bool? SavedChoiceInEffect { get; set; }

    /// <summary>
    /// Gets or sets why a saved Read aloud model choice is not in effect, when it has fallen back.
    /// </summary>
    public string? Warning { get; set; }
}
