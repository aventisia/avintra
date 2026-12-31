namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents a payload to import a skill from a public GitHub location.
/// </summary>
public class ImportSkillFromGitHubDto
{
    /// <summary>
    /// Gets or sets the name of the skill. Max-255 characters.
    /// </summary>
    [StringLength(255)]
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the description of the skill.
    /// </summary>
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets the ID of the folder the imported skill belongs to, or null when it is unfiled.
    /// </summary>
    public Guid? FolderId { get; set; }

    /// <summary>
    /// Gets or sets the public GitHub repo, subfolder, or raw SKILL.md URL to import from. Max-2048 characters.
    /// </summary>
    [StringLength(2048)]
    public required string GitHubUrl { get; set; }

    /// <summary>
    /// Gets or sets whether the component is platform-managed or custom.
    /// </summary>
    public ComponentTypeEnum? Type { get; set; }

    /// <summary>
    /// Gets or sets a value indicating whether this skill is globally provided by the platform.
    /// </summary>
    public bool IsGlobal { get; set; }
}
