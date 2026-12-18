namespace WorkspaceAPIs.Services;

/// <summary>
/// Represents a service for browsing and restoring skill versions.
/// </summary>
public interface ISkillRegistryVersionService
{
    /// <summary>
    /// Retrieves the metadata list of versions for a skill, newest first.
    /// </summary>
    /// <param name="skillId">The ID of the skill.</param>
    /// <returns>The task result contains the service response with the version metadata list.</returns>
    Task<ServiceResponse<IEnumerable<SkillVersionDto>>> GetSkillVersionsAsync(Guid skillId);

    /// <summary>
    /// Retrieves one skill version including its captured metadata and files.
    /// </summary>
    /// <param name="skillId">The ID of the skill.</param>
    /// <param name="versionId">The ID of the version.</param>
    /// <returns>The task result contains the service response with the version snapshot.</returns>
    Task<ServiceResponse<SkillVersionDetailDto>> GetSkillVersionAsync(Guid skillId, Guid versionId);

    /// <summary>
    /// Makes a version the current version and restores the live skill and files to its snapshot.
    /// </summary>
    /// <param name="skillId">The ID of the skill.</param>
    /// <param name="versionId">The ID of the version to make current.</param>
    /// <returns>The task result contains the service response with the chosen version snapshot.</returns>
    Task<ServiceResponse<SkillVersionDetailDto>> MakeSkillVersionCurrentAsync(Guid skillId, Guid versionId);
}
