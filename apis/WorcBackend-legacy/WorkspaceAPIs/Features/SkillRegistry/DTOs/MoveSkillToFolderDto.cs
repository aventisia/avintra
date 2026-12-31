namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Represents the payload used to move a skill into a folder or to the unfiled list.
/// </summary>
public class MoveSkillToFolderDto
{
    /// <summary>
    /// Gets or sets the unique identifier of the skill to move.
    /// </summary>
    [RequiredGuid]
    public Guid SkillId { get; set; }

    /// <summary>
    /// Gets or sets the unique identifier of the target folder. Null removes the skill from its folder.
    /// </summary>
    public Guid? FolderId { get; set; }
}
