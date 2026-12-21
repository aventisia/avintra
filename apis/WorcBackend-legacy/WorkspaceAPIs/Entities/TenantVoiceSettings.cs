namespace WorkspaceAPIs.Entities;

/// <summary>
/// Holds a workspace's Home chat voice settings: whether Dictation and Read aloud are enabled,
/// and the speech models and credentials they use. There is one row per tenant.
/// </summary>
[Table("ai_TenantVoiceSettings")]
public class TenantVoiceSettings : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the unique identifier for the tenant, enabling multi-tenancy support.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether Home chat offers Dictation to workspace members.
    /// </summary>
    public bool DictationEnabled { get; set; } = true;

    /// <summary>
    /// Gets or sets the provider of the saved speech-to-text model. Null when the platform model is chosen.
    /// </summary>
    public LLMProviderTypesEnum? DictationProviderType { get; set; }

    /// <summary>
    /// Gets or sets the normalized identifier of the saved speech-to-text model.
    /// </summary>
    [MaxLength(255)]
    public string? DictationModelId { get; set; }

    /// <summary>
    /// Gets or sets the vault credential of the saved speech-to-text model. Null for the platform model.
    /// </summary>
    public Guid? DictationCredentialId { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether the saved Dictation choice is the platform model on platform credits.
    /// </summary>
    public bool DictationUsesPlatformCredits { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether Home chat offers Read aloud to workspace members.
    /// </summary>
    public bool ReadAloudEnabled { get; set; } = true;

    /// <summary>
    /// Gets or sets the provider of the saved text-to-speech model. Null when the browser voice is used.
    /// </summary>
    public LLMProviderTypesEnum? ReadAloudProviderType { get; set; }

    /// <summary>
    /// Gets or sets the normalized identifier of the saved text-to-speech model.
    /// </summary>
    [MaxLength(255)]
    public string? ReadAloudModelId { get; set; }

    /// <summary>
    /// Gets or sets the vault credential of the saved text-to-speech model.
    /// </summary>
    public Guid? ReadAloudCredentialId { get; set; }

    /// <summary>
    /// Gets or sets the optional provider voice identifier used for Read aloud.
    /// </summary>
    [MaxLength(255)]
    public string? ReadAloudVoiceId { get; set; }
}
