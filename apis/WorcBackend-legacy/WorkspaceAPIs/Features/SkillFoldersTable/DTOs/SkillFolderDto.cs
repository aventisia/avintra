namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents skill folder data returned by folder APIs.
/// </summary>
public class SkillFolderDto
{
    /// <summary>
    /// Gets or sets the unique identifier of the folder.
    /// </summary>
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether this folder is platform-wide and visible to every tenant.
    /// </summary>
    public bool IsGlobal { get; set; }

    /// <summary>
    /// Gets or sets the name of the folder.
    /// </summary>
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the description of the folder.
    /// </summary>
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets the palette color key of the folder, or null when none was chosen.
    /// </summary>
    public string? Color { get; set; }

    /// <summary>
    /// Gets or sets the number of skills assigned to the folder when the caller can manage it; otherwise 0.
    /// </summary>
    public int SkillCount { get; set; }
}
