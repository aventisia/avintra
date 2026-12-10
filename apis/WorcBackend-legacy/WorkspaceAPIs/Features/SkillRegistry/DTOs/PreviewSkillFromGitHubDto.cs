namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents a payload to preview a skill from a public GitHub location.
/// </summary>
public class PreviewSkillFromGitHubDto
{
    /// <summary>
    /// Gets or sets the public GitHub repo, subfolder, or raw SKILL.md URL to preview from. Max-2048 characters.
    /// </summary>
    [StringLength(2048)]
    public required string GitHubUrl { get; set; }
}
