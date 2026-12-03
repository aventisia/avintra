namespace AccountsAPIs.Entities;

/// <summary>
/// Represents a platform-level credential that only the super administrator manages and that no tenant can read or decrypt directly.
/// </summary>
[Table("PlatformVaultCredentials")]
public class PlatformVaultCredential : BaseEntity
{
    /// <summary>
    /// Gets or sets the unique name of the credential (max 200 characters).
    /// </summary>
    [StringLength(200)]
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the credential type name, unique across platform credentials (max 100 characters).
    /// </summary>
    [StringLength(100)]
    public required string Type { get; set; }

    /// <summary>
    /// Gets or sets an optional description of the credential.
    /// </summary>
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets the sanitized non-secret data in JSON format.
    /// </summary>
    public required string Data { get; set; }

    /// <summary>
    /// Gets or sets the JSON map of secret field names to their encrypted values.
    /// </summary>
    public required string EncryptedValues { get; set; }
}
