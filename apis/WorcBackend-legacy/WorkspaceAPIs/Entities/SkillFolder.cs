namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents a folder that groups skills, either platform-wide or within one tenant.
/// </summary>
[Table("ai_SkillFolders")]
public class SkillFolder : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the tenant record's primary key for global filter (multi tenancy architecture).
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether this folder is platform-wide and visible to every tenant.
    /// </summary>
    public bool IsGlobal { get; set; }

    /// <summary>
    /// Gets or sets the name of the folder. Max-50 characters.
    /// </summary>
    [MaxLength(50)]
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the description of the folder. Max-250 characters.
    /// </summary>
    [MaxLength(250)]
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets the palette color key of the folder (e.g. "indigo"). Max-20 characters.
    /// </summary>
    [MaxLength(20)]
    public string? Color { get; set; }
}
