namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A text model the Home composer may offer to every workspace member,
/// without credential names or other provider settings.
/// </summary>
public class HomeChatModelDto
{
    /// <summary>
    /// Gets or sets the type of the external model provider.
    /// </summary>
    public LLMProviderTypesEnum ProviderType { get; set; }

    /// <summary>
    /// Gets or sets the identifier of the enabled model.
    /// </summary>
    public string ModelId { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets a value indicating whether the model runs on the platform's credits.
    /// </summary>
    public bool UsesPlatformCredits { get; set; }
}
