namespace WorkspaceAPIs.Services;

/// <summary>
/// Records skill versions and applies the metadata and rename side effects shared by skill mutations.
/// </summary>
public interface ISkillRegistryVersionRecorder
{
    /// <summary>
    /// Applies front-matter name and description from a root SKILL.md to the skill, returning an error message when the name is rejected.
    /// </summary>
    /// <param name="skill">The skill to update in place.</param>
    /// <param name="markdown">The root SKILL.md content.</param>
    Task<string?> ApplyRootSkillMarkdownMetadataAsync(Skill skill, string markdown);

    /// <summary>
    /// Validates a snapshot name against the skill name rules, returning an error message when it is rejected.
    /// </summary>
    /// <param name="skill">The skill being renamed or reverted.</param>
    /// <param name="snapshotName">The requested snapshot name.</param>
    Task<string?> ValidateVersionNameAsync(Skill skill, string snapshotName);

    /// <summary>
    /// Rewrites stored flow graph and resource-reference skill names from an old name to a new name.
    /// </summary>
    /// <param name="skill">The renamed skill.</param>
    /// <param name="oldName">The former skill name.</param>
    /// <param name="newName">The new skill name.</param>
    Task RewriteSkillReferencesAsync(Skill skill, string oldName, string newName);

    /// <summary>
    /// Records an immutable current version snapshot for a skill and prunes older non-current versions.
    /// </summary>
    /// <param name="skill">The skill after the change.</param>
    /// <param name="files">The skill files after the change.</param>
    /// <param name="changeSummary">One-line summary of the change.</param>
    Task RecordSkillVersionAsync(Skill skill, IReadOnlyCollection<SkillFile> files, string changeSummary);
}
