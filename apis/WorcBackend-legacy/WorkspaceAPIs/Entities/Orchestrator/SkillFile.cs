namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents a file associated with a skill, such as SKILL.md or supporting scripts.
/// File content is stored directly in the database as text for easy retrieval and sync.
/// </summary>
[Table("ai_SkillFiles")]
public class SkillFile : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the tenant record's primary key for global filter (multi tenancy architecture).
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the ID of the space this skill file belongs to.
    /// Null indicates the file is in the default "Central" space (shared across the tenant).
    /// </summary>
    public Guid? SpaceId { get; set; }

    /// <summary>
    /// Gets or sets the ID of the skill this file belongs to.
    /// </summary>
    public Guid SkillId { get; set; }

    /// <summary>
    /// Gets or sets the file's path relative to the skill folder, using forward slashes. Max-255 characters.
    /// </summary>
    [MaxLength(255)]
    public required string FileName { get; set; }

    /// <summary>
    /// Gets or sets the text content of the file.
    /// </summary>
    public required string Content { get; set; }

    /// <summary>
    /// Gets or sets the type of the file (e.g., markdown, python, shell, javascript).
    /// </summary>
    [MaxLength(50)]
    public string? FileType { get; set; }

    /// <summary>
    /// Gets or sets whether chat may run this file as a skill script.
    /// </summary>
    public bool IsRunnable { get; set; }

    /// <summary>
    /// Gets or sets the comma-separated packages the script needs. Max-500 characters.
    /// </summary>
    [MaxLength(500)]
    public string? RunnablePackages { get; set; }

    /// <summary>
    /// Gets or sets the script's timeout in seconds.
    /// </summary>
    public int? RunnableTimeoutSeconds { get; set; }

    /// <summary>
    /// Navigation property to the parent skill.
    /// </summary>
    [ForeignKey("SkillId")]
    public virtual Skill? Skill { get; set; }
}
