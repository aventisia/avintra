namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents a personal vault credential, owned by the calling user alone.
/// </summary>
public class PersonalVaultCredentialDto
{
    /// <summary>
    /// Gets or sets the created credential identifier.
    /// </summary>
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets the credential name (max 255 chars).
    /// </summary>
    [StringLength(255)]
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the vault credential type.
    /// </summary>
    public required VaultCredentialTypesEnum Type { get; set; }

    /// <summary>
    /// Gets or sets the key material for key-based credentials. OAuth credentials omit it.
    /// </summary>
    public object? Data { get; set; }

    /// <summary>
    /// Gets or sets the Corsair OAuth connect URL returned after create.
    /// </summary>
    [System.Text.Json.Serialization.JsonPropertyName("oauthConnectUrl")]
    public string? OAuthConnectUrl { get; set; }
}
