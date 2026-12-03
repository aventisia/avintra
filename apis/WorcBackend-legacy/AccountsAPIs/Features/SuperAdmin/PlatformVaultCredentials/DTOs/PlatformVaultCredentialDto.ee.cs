namespace AccountsAPIs.DTOs;

public class PlatformVaultCredentialDto
{
    /// <summary>
    /// Gets or sets the credential ID; empty when inserting.
    /// </summary>
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets the credential name (max 200 characters).
    /// </summary>
    [StringLength(200)]
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the credential type name (max 100 characters).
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
    /// Gets or sets the secret field names mapped to their encrypted values; an empty value keeps the stored secret on update.
    /// </summary>
    public Dictionary<string, string> EncryptedValues { get; set; } = new();
}
