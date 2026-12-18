namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents an immutable snapshot version of a skill and its files.
/// </summary>
[Table("ai_SkillVersions")]
public class SkillVersion : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the tenant record's primary key for global filter (multi tenancy architecture).
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the ID of the skill this version belongs to.
    /// </summary>
    public Guid SkillId { get; set; }

    /// <summary>
    /// Gets or sets the monotonically increasing version number within the skill.
    /// </summary>
    public int VersionNumber { get; set; }

    /// <summary>
    /// Gets or sets the JSON snapshot of the skill name, description and files.
    /// </summary>
    public required string SnapshotJson { get; set; }

    /// <summary>
    /// Gets or sets the one-line summary of how this version arrived. Max-500 characters.
    /// </summary>
    [MaxLength(500)]
    public required string ChangeSummary { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether this version is the current version of the skill.
    /// </summary>
    public bool IsCurrent { get; set; }

    /// <summary>
    /// Navigation property to the parent skill.
    /// </summary>
    [ForeignKey("SkillId")]
    public virtual Skill? Skill { get; set; }
}
