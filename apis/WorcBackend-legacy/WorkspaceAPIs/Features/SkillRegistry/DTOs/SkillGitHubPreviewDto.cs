namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents a preview of a skill fetched from a public GitHub location.
/// </summary>
public class SkillGitHubPreviewDto
{
    /// <summary>
    /// Gets or sets the suggested skill name in kebab-case.
    /// </summary>
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the suggested skill description from SKILL.md front-matter.
    /// </summary>
    public string Description { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the number of files that would be imported.
    /// </summary>
    public int FileCount { get; set; }

    /// <summary>
    /// Gets or sets the number of nested files that would be skipped.
    /// </summary>
    public int SkippedNested { get; set; }
}
