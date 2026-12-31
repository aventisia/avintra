namespace WorkspaceAPIs.Controllers;

/// <summary>
/// Controller for managing skill registry CRUD operations.
/// </summary>
[Route("skill-registry")]
[ApiController]
[Authorize]
public class SkillRegistryController : BaseApiController
{
    private readonly ISkillRegistryService _skillRegistryService;

    public SkillRegistryController(ISkillRegistryService skillRegistryService)
    {
        _skillRegistryService = skillRegistryService;
    }

    // Retrieves list of skills (personal and shared with the current user).
    [HttpGet("list")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<SkillDto>>>> GetSkills()
    {
        return ResultHelper(await _skillRegistryService.GetSkillsAsync());
    }

    // Checks the availability of a skill name.
    // Any authenticated user may check availability; creation is authorized per-record in the service.
    [HttpPost("is-available")]
    public async Task<ActionResult<ServiceResponse<TrueFalseResultDto>>> IsSkillNameAvailable(
        [FromQuery] Guid? skillId,
        [FromBody] CheckAvailabilityDto checkAvailabilityDto)
    {
        return ResultHelper(await _skillRegistryService.IsSkillNameAvailableAsync(skillId, checkAvailabilityDto));
    }

    // Retrieves a skill by its ID.
    [HttpGet("{skillId}")]
    public async Task<ActionResult<ServiceResponse<SkillDto>>> GetSkillById(Guid skillId)
    {
        return ResultHelper(await _skillRegistryService.GetSkillByIdAsync(skillId));
    }

    // Retrieves a skill by its name within the current environment.
    [HttpGet("by-name/{skillName}")]
    public async Task<ActionResult<ServiceResponse<SkillDto>>> GetSkillByName(string skillName)
    {
        return ResultHelper(await _skillRegistryService.GetSkillByNameAsync(skillName));
    }

    // Creates a new skill.
    // Creation is open to all roles (e.g. TD); ownership is assigned in the service.
    [HttpPost]
    public async Task<ActionResult<ServiceResponse<SkillDto>>> CreateSkill([FromBody] SkillDto skillDto)
    {
        return ResultHelper(await _skillRegistryService.InsertSkillAsync(skillDto));
    }

    // Imports a skill with files from a public GitHub location.
    [HttpPost("import-from-github")]
    public async Task<ActionResult<ServiceResponse<SkillDto>>> ImportSkillFromGitHub([FromBody] ImportSkillFromGitHubDto importDto, CancellationToken cancellationToken)
    {
        return ResultHelper(await _skillRegistryService.ImportSkillFromGitHubAsync(importDto, cancellationToken));
    }

    // Previews a skill from a public GitHub location without creating it.
    [HttpPost("preview-from-github")]
    public async Task<ActionResult<ServiceResponse<SkillGitHubPreviewDto>>> PreviewSkillFromGitHub([FromBody] PreviewSkillFromGitHubDto previewDto, CancellationToken cancellationToken)
    {
        return ResultHelper(await _skillRegistryService.PreviewSkillFromGitHubAsync(previewDto, cancellationToken));
    }

    // Updates an existing skill.
    [HttpPut]
    public async Task<ActionResult<ServiceResponse<SkillDto>>> UpdateSkill([FromBody] SkillDto skillDto)
    {
        return ResultHelper(await _skillRegistryService.UpdateSkillAsync(skillDto));
    }

    /// <summary>
    /// Moves a skill into a folder or to the unfiled list.
    /// </summary>
    [HttpPut("folder")]
    public async Task<ActionResult<ServiceResponse<bool>>> MoveSkillToFolder([FromBody] MoveSkillToFolderDto moveSkillToFolderDto)
    {
        return ResultHelper(await _skillRegistryService.MoveSkillToFolderAsync(moveSkillToFolderDto));
    }

    // Deletes a skill by its ID.
    [HttpDelete("{skillId}")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteSkill(Guid skillId)
    {
        return ResultHelper(await _skillRegistryService.DeleteSkillAsync(skillId));
    }

    // Deletes multiple skills.
    [HttpPost("delete-multiple")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteMultipleSkills([FromBody] List<Guid> skillIds)
    {
        return ResultHelper(await _skillRegistryService.DeleteSkillsAsync(skillIds));
    }

    // Retrieves all skills and files for desktop sync.
    [HttpGet("sync")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<SkillSyncDto>>>> GetSkillsForSync()
    {
        return ResultHelper(await _skillRegistryService.GetSkillsForSyncAsync());
    }

    // Retrieves the platform default skills available to the tenant; disabled ones are returned only to admins who ask for them.
    [HttpGet("platform")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<SkillDto>>>> GetPlatformSkills([FromQuery] bool includeDisabled = false)
    {
        return ResultHelper(await _skillRegistryService.GetPlatformSkillsAsync(includeDisabled));
    }

    // Retrieves skills in select-option format for dropdowns, limited to those the given agent may use.
    [HttpGet("skills-to-select")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<SelectOption>>>> GetSelectableSkillOptions([FromQuery] Guid? flowId)
    {
        return ResultHelper(await _skillRegistryService.GetSelectableSkillOptionsAsync(flowId));
    }

    /// <summary>
    /// Enables or disables a library skill for the current tenant.
    /// </summary>
    [HttpPost("{skillId}/enabled-state")]
    [Authorize(Roles = "TA,OM,SA")]
    public async Task<ActionResult<ServiceResponse<SkillDto>>> SetSkillEnabledState(Guid skillId, [FromBody] SetSkillEnabledStateRequest request)
    {
        if (request.IsEnabled is null)
        {
            return ResultHelper(ServiceResponse<SkillDto>.Create("The isEnabled field is required.", 400));
        }

        return ResultHelper(await _skillRegistryService.SetSkillEnabledStateAsync(skillId, request.IsEnabled.Value));
    }

    /// <summary>
    /// Enables or disables a global library skill for the platform.
    /// </summary>
    [HttpPost("{skillId}/global-state")]
    [Authorize(Roles = "SA")]
    public async Task<ActionResult<ServiceResponse<SkillDto>>> SetSkillGlobalState(Guid skillId, [FromBody] SetSkillGlobalStateRequest request)
    {
        if (request.IsEnabled is null)
        {
            return ResultHelper(ServiceResponse<SkillDto>.Create("The isEnabled field is required.", 400));
        }

        return ResultHelper(await _skillRegistryService.SetSkillGlobalStateAsync(skillId, request.IsEnabled.Value));
    }
}
