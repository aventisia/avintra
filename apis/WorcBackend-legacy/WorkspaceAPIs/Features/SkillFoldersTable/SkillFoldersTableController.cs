namespace WorkspaceAPIs.Controllers;

[Route("skill-folder"), ApiController, Authorize]
public class SkillFoldersTableController : BaseApiController
{
    private readonly ISkillFoldersTableService _skillFoldersTableService;

    public SkillFoldersTableController(ISkillFoldersTableService skillFoldersTableService)
    {
        _skillFoldersTableService = skillFoldersTableService;
    }

    /// <summary>
    /// Retrieves the platform folders and the current tenant's folders.
    /// </summary>
    [HttpGet("list")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<SkillFolderDto>>>> GetSkillFolders()
    {
        return ResultHelper(await _skillFoldersTableService.GetSkillFoldersAsync());
    }

    /// <summary>
    /// Inserts a new folder for the current tenant.
    /// </summary>
    [HttpPost]
    [Authorize(Roles = "TA,OM")]
    public async Task<ActionResult<ServiceResponse<SkillFolderDto>>> InsertSkillFolder([FromBody] InsertSkillFolderDto insertSkillFolderDto)
    {
        return ResultHelper(await _skillFoldersTableService.InsertSkillFolderAsync(insertSkillFolderDto));
    }

    /// <summary>
    /// Inserts a new platform-wide folder and merges any tenant folders with the same name into it.
    /// </summary>
    [HttpPost("platform")]
    [Authorize(Roles = "SA")]
    public async Task<ActionResult<ServiceResponse<SkillFolderDto>>> InsertPlatformSkillFolder([FromBody] InsertSkillFolderDto insertSkillFolderDto)
    {
        return ResultHelper(await _skillFoldersTableService.InsertPlatformSkillFolderAsync(insertSkillFolderDto));
    }

    /// <summary>
    /// Updates an existing folder of the current tenant.
    /// </summary>
    [HttpPut]
    [Authorize(Roles = "TA,OM")]
    public async Task<ActionResult<ServiceResponse<SkillFolderDto>>> UpdateSkillFolder([FromBody] UpdateSkillFolderDto updateSkillFolderDto)
    {
        return ResultHelper(await _skillFoldersTableService.UpdateSkillFolderAsync(updateSkillFolderDto));
    }

    /// <summary>
    /// Updates an existing platform-wide folder and merges any tenant folders with the same name into it.
    /// </summary>
    [HttpPut("platform")]
    [Authorize(Roles = "SA")]
    public async Task<ActionResult<ServiceResponse<SkillFolderDto>>> UpdatePlatformSkillFolder([FromBody] UpdateSkillFolderDto updateSkillFolderDto)
    {
        return ResultHelper(await _skillFoldersTableService.UpdatePlatformSkillFolderAsync(updateSkillFolderDto));
    }

    /// <summary>
    /// Deletes an existing folder of the current tenant and unfiles its skills.
    /// </summary>
    [HttpDelete("{folderId}")]
    [Authorize(Roles = "TA,OM")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteSkillFolder(Guid folderId)
    {
        return ResultHelper(await _skillFoldersTableService.DeleteSkillFolderAsync(folderId));
    }

    /// <summary>
    /// Deletes an existing platform-wide folder and unfiles its skills.
    /// </summary>
    [HttpDelete("platform/{folderId}")]
    [Authorize(Roles = "SA")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeletePlatformSkillFolder(Guid folderId)
    {
        return ResultHelper(await _skillFoldersTableService.DeletePlatformSkillFolderAsync(folderId));
    }
}
