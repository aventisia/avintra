namespace WorkspaceAPIs.Services;

public interface ISkillFoldersTableService
{
    /// <summary>
    /// Retrieves the platform folders and the current tenant's folders.
    /// </summary>
    Task<ServiceResponse<IEnumerable<SkillFolderDto>>> GetSkillFoldersAsync();

    /// <summary>
    /// Inserts a new folder for the current tenant.
    /// </summary>
    Task<ServiceResponse<SkillFolderDto>> InsertSkillFolderAsync(InsertSkillFolderDto insertSkillFolderDto);

    /// <summary>
    /// Inserts a new platform-wide folder and merges any tenant folders with the same name into it.
    /// </summary>
    Task<ServiceResponse<SkillFolderDto>> InsertPlatformSkillFolderAsync(InsertSkillFolderDto insertSkillFolderDto);

    /// <summary>
    /// Updates an existing folder of the current tenant.
    /// </summary>
    Task<ServiceResponse<SkillFolderDto>> UpdateSkillFolderAsync(UpdateSkillFolderDto updateSkillFolderDto);

    /// <summary>
    /// Updates an existing platform-wide folder and merges any tenant folders with the same name into it.
    /// </summary>
    Task<ServiceResponse<SkillFolderDto>> UpdatePlatformSkillFolderAsync(UpdateSkillFolderDto updateSkillFolderDto);

    /// <summary>
    /// Deletes an existing folder of the current tenant and unfiles its skills.
    /// </summary>
    Task<ServiceResponse<bool>> DeleteSkillFolderAsync(Guid folderId);

    /// <summary>
    /// Deletes an existing platform-wide folder and unfiles its skills.
    /// </summary>
    Task<ServiceResponse<bool>> DeletePlatformSkillFolderAsync(Guid folderId);
}
