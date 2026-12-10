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
    /// Gets or sets the public GitHub repo, subfolder, or raw SKILL.md URL to import from. Max-2048 characters.
    /// </summary>
    [StringLength(2048)]
    public required string GitHubUrl { get; set; }
}
