namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents a data transfer object for a skill file record.
/// </summary>
public class SkillFileDto
{
    /// <summary>
    /// Gets or sets the primary key of the skill file record.
    /// </summary>
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets the ID of the skill this file belongs to.
    /// </summary>
    [RequiredGuid]
    public Guid SkillId { get; set; }

    /// <summary>
    /// Gets or sets the file's path relative to the skill folder, using forward slashes. Max-255 characters.
    /// </summary>
    [StringLength(255)]
    public required string FileName { get; set; }

    /// <summary>
    /// Gets or sets the text content of the file. Null when content is not requested,
    /// so list responses never carry file bodies.
    /// </summary>
    public string? Content { get; set; }

    /// <summary>
    /// Gets or sets the type of the file (e.g., markdown, python, shell, javascript).
    /// Max-50 characters.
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

    /// <summary>
    /// Gets or sets the username of the user who created the skill file record.
    /// </summary>
    public string? CreatedBy { get; set; }

    /// <summary>
    /// Gets or sets the date and time when the skill file record was created.
    /// </summary>
    public DateTimeOffset? CreatedOn { get; set; }
}

/// <summary>
/// Represents a payload to register a new file under a skill.
/// </summary>
public class RegisterSkillFileDto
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
    /// Gets or sets the type of the file (e.g., markdown, python, shell, javascript).
    /// Max-50 characters.
    /// </summary>
    [StringLength(50)]
    public string? FileType { get; set; }
}

/// <summary>
/// Represents a payload to update a skill file's text content.
/// </summary>
public class UpdateSkillFileDto
{
    /// <summary>
    /// Gets or sets the text content of the file.
    /// </summary>
    public required string Content { get; set; }
}

/// <summary>
/// Represents a payload to rename a skill file's path.
/// </summary>
public class RenameSkillFileDto
{
    /// <summary>
    /// Gets or sets the new file path relative to the skill folder, using forward slashes. Max-255 characters.
    /// </summary>
    [StringLength(255)]
    public required string FileName { get; set; }
}

/// <summary>
/// Represents a payload to rename a skill folder path.
/// </summary>
public class RenameSkillFolderDto
{
    /// <summary>
    /// Gets or sets the current folder path relative to the skill folder, using forward slashes. Max-255 characters.
    /// </summary>
    [StringLength(255)]
    public required string FolderPath { get; set; }

    /// <summary>
    /// Gets or sets the new folder path relative to the skill folder, using forward slashes. Max-255 characters.
    /// </summary>
    [StringLength(255)]
    public required string NewFolderPath { get; set; }
}

/// <summary>
/// Represents a payload to mark a skill file runnable and state what it needs.
/// </summary>
public class UpdateSkillFileRunnableDto
{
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

/// <summary>
/// Represents a skill with all its files for desktop sync.
/// </summary>
public class SkillSyncDto
{
    /// <summary>
    /// Gets or sets the name of the skill.
    /// </summary>
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the description of the skill.
    /// </summary>
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets the collection of files associated with the skill.
    /// </summary>
    public List<SkillFileDto> Files { get; set; } = new List<SkillFileDto>();
}
