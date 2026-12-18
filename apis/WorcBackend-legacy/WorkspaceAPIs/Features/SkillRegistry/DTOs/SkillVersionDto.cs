namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents metadata for one immutable version of a skill.
/// </summary>
public class SkillVersionDto
{
    /// <summary>
    /// Gets or sets the primary key of the skill version record.
    /// </summary>
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets the ID of the skill this version belongs to.
    /// </summary>
    [RequiredGuid]
    public Guid SkillId { get; set; }

    /// <summary>
    /// Gets or sets the monotonically increasing version number within the skill.
    /// </summary>
    public int VersionNumber { get; set; }

    /// <summary>
    /// Gets or sets the one-line summary of how this version arrived. Max-500 characters.
    /// </summary>
    [StringLength(500)]
    public required string ChangeSummary { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether this version is the current version of the skill.
    /// </summary>
    public bool IsCurrent { get; set; }

    /// <summary>
    /// Gets or sets the username of the user who created the skill version record.
    /// </summary>
    public string? CreatedBy { get; set; }

    /// <summary>
    /// Gets or sets the date and time when the skill version record was created.
    /// </summary>
    public DateTimeOffset? CreatedOn { get; set; }
}

/// <summary>
/// Represents one skill version including its captured skill metadata and files.
/// </summary>
public class SkillVersionDetailDto
{
    /// <summary>
    /// Gets or sets the primary key of the skill version record.
    /// </summary>
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets the ID of the skill this version belongs to.
    /// </summary>
    [RequiredGuid]
    public Guid SkillId { get; set; }

    /// <summary>
    /// Gets or sets the monotonically increasing version number within the skill.
    /// </summary>
    public int VersionNumber { get; set; }

    /// <summary>
    /// Gets or sets the one-line summary of how this version arrived. Max-500 characters.
    /// </summary>
    [StringLength(500)]
    public required string ChangeSummary { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether this version is the current version of the skill.
    /// </summary>
    public bool IsCurrent { get; set; }

    /// <summary>
    /// Gets or sets the username of the user who created the skill version record.
    /// </summary>
    public string? CreatedBy { get; set; }

    /// <summary>
    /// Gets or sets the date and time when the skill version record was created.
    /// </summary>
    public DateTimeOffset? CreatedOn { get; set; }

    /// <summary>
    /// Gets or sets the skill name captured in the version snapshot. Max-255 characters.
    /// </summary>
    [StringLength(255)]
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the skill description captured in the version snapshot.
    /// </summary>
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets the files captured in the version snapshot.
    /// </summary>
    public List<SkillVersionFileDto> Files { get; set; } = new();
}

/// <summary>
/// Represents one file captured in a skill version snapshot.
/// </summary>
public class SkillVersionFileDto
{
    /// <summary>
    /// Gets or sets the file's path relative to the skill folder, using forward slashes. Max-255 characters.
    /// </summary>
    [StringLength(255)]
    public required string FileName { get; set; }

    /// <summary>
    /// Gets or sets the text content of the file.
    /// </summary>
    public required string Content { get; set; }

    /// <summary>
    /// Gets or sets the type of the file (e.g., markdown, python, shell, javascript). Max-50 characters.
    /// </summary>
    [StringLength(50)]
    public string? FileType { get; set; }

    /// <summary>
    /// Gets or sets whether chat may run this file as a skill script.
    /// </summary>
    public bool IsRunnable { get; set; }

    /// <summary>
    /// Gets or sets the comma-separated packages the script needs. Max-500 characters.
    /// </summary>
    [StringLength(500)]
    public string? RunnablePackages { get; set; }

    /// <summary>
    /// Gets or sets the script's timeout in seconds.
    /// </summary>
    public int? RunnableTimeoutSeconds { get; set; }
}
