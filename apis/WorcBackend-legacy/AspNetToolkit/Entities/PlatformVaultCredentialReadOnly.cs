namespace AspNetToolkit.Entities;

/// <summary>
/// Read-only projection of the AccountsDb "PlatformVaultCredentials" table.
/// Used by WorkspaceAPIs to resolve platform credentials for platform-level integrations.
/// </summary>
[Table("PlatformVaultCredentials")]
public class PlatformVaultCredentialReadOnly
{
    [Key]
    public Guid Id { get; set; }

    public required string Name { get; set; }

    public required string Type { get; set; }

    public string? Description { get; set; }

    public required string Data { get; set; }

    public required string EncryptedValues { get; set; }

    public DateTimeOffset CreatedOn { get; set; }

    public DateTimeOffset LastModifiedOn { get; set; }
}
