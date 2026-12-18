namespace WorkspaceAPIs.Controllers;

/// <summary>
/// Controller for browsing and restoring skill versions.
/// </summary>
[Route("skill-registry")]
[ApiController]
[Authorize]
public class SkillRegistryVersionController : BaseApiController
{
    private readonly ISkillRegistryVersionService _skillRegistryVersionService;

    public SkillRegistryVersionController(ISkillRegistryVersionService skillRegistryVersionService)
    {
        _skillRegistryVersionService = skillRegistryVersionService;
    }

    /// <summary>
    /// Retrieves the metadata list of versions for a skill, newest first.
    /// </summary>
    [HttpGet("{skillId}/versions")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<SkillVersionDto>>>> GetSkillVersions(Guid skillId)
    {
        return ResultHelper(await _skillRegistryVersionService.GetSkillVersionsAsync(skillId));
    }

    /// <summary>
    /// Retrieves one skill version including its captured metadata and files.
    /// </summary>
    [HttpGet("{skillId}/versions/{versionId}")]
    public async Task<ActionResult<ServiceResponse<SkillVersionDetailDto>>> GetSkillVersion(Guid skillId, Guid versionId)
    {
        return ResultHelper(await _skillRegistryVersionService.GetSkillVersionAsync(skillId, versionId));
    }

    /// <summary>
    /// Makes a version the current version and restores the live skill and files to its snapshot.
    /// </summary>
    [HttpPost("{skillId}/versions/{versionId}/make-current")]
    public async Task<ActionResult<ServiceResponse<SkillVersionDetailDto>>> MakeSkillVersionCurrent(Guid skillId, Guid versionId)
    {
        return ResultHelper(await _skillRegistryVersionService.MakeSkillVersionCurrentAsync(skillId, versionId));
    }
}
