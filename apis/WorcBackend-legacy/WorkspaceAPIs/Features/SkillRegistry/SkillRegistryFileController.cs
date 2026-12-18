namespace WorkspaceAPIs.Controllers;

/// <summary>
/// Controller for managing skill registry file operations.
/// </summary>
[Route("skill-registry")]
[ApiController]
[Authorize]
public class SkillRegistryFileController : BaseApiController
{
    private readonly ISkillRegistryFileService _skillRegistryFileService;

    public SkillRegistryFileController(ISkillRegistryFileService skillRegistryFileService)
    {
        _skillRegistryFileService = skillRegistryFileService;
    }

    // Retrieves all files for a specific skill.
    [HttpGet("{skillId}/files")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<SkillFileDto>>>> GetSkillFiles(Guid skillId)
    {
        return ResultHelper(await _skillRegistryFileService.GetSkillFilesAsync(skillId));
    }

    // Retrieves a single file (including its content) for a specific skill.
    [HttpGet("{skillId}/files/{fileId}")]
    public async Task<ActionResult<ServiceResponse<SkillFileDto>>> GetSkillFile(Guid skillId, Guid fileId)
    {
        return ResultHelper(await _skillRegistryFileService.GetSkillFileAsync(skillId, fileId));
    }

    // Registers a file under a specific skill.
    // Edit access is verified per-record in the service (owner or edit-level share).
    [HttpPost("{skillId}/files")]
    public async Task<ActionResult<ServiceResponse<SkillFileDto>>> RegisterSkillFile(Guid skillId, [FromBody] RegisterSkillFileDto registerSkillFileDto)
    {
        return ResultHelper(await _skillRegistryFileService.RegisterSkillFileAsync(skillId, registerSkillFileDto));
    }

    /// <summary>
    /// Updates the text content of a skill file.
    /// </summary>
    [HttpPut("{skillId}/files/{fileId}")]
    public async Task<ActionResult<ServiceResponse<SkillFileDto>>> UpdateSkillFile(Guid skillId, Guid fileId, [FromBody] UpdateSkillFileDto updateSkillFileDto)
    {
        return ResultHelper(await _skillRegistryFileService.UpdateSkillFileAsync(skillId, fileId, updateSkillFileDto));
    }

    /// <summary>
    /// Renames a skill file's path while preserving its content and script settings.
    /// </summary>
    [HttpPut("{skillId}/files/{fileId}/rename")]
    public async Task<ActionResult<ServiceResponse<SkillFileDto>>> RenameSkillFile(Guid skillId, Guid fileId, [FromBody] RenameSkillFileDto renameSkillFileDto)
    {
        return ResultHelper(await _skillRegistryFileService.RenameSkillFileAsync(skillId, fileId, renameSkillFileDto));
    }

    /// <summary>
    /// Renames a skill folder path, moving every file under it while preserving content and settings.
    /// </summary>
    [HttpPut("{skillId}/folders/rename")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<SkillFileDto>>>> RenameSkillFolder(Guid skillId, [FromBody] RenameSkillFolderDto renameSkillFolderDto)
    {
        return ResultHelper(await _skillRegistryFileService.RenameSkillFolderAsync(skillId, renameSkillFolderDto));
    }

    /// <summary>
    /// Marks a skill file runnable or not, with the packages and timeout it needs.
    /// </summary>
    [HttpPut("{skillId}/files/{fileId}/runnable")]
    public async Task<ActionResult<ServiceResponse<SkillFileDto>>> UpdateSkillFileRunnable(Guid skillId, Guid fileId, [FromBody] UpdateSkillFileRunnableDto updateSkillFileRunnableDto)
    {
        return ResultHelper(await _skillRegistryFileService.UpdateSkillFileRunnableAsync(skillId, fileId, updateSkillFileRunnableDto));
    }

    // Deletes a specific file from a skill.
    [HttpDelete("{skillId}/files/{fileId}")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteSkillFile(Guid skillId, Guid fileId)
    {
        return ResultHelper(await _skillRegistryFileService.DeleteSkillFileAsync(skillId, fileId));
    }

    // Downloads all files for a skill as a zip archive.
    [HttpGet("{skillId}/files/download")]
    public async Task<IActionResult> DownloadSkillAsZip(Guid skillId)
    {
        var result = await _skillRegistryFileService.DownloadSkillAsZipAsync(skillId);
        if (result.StatusCode != 200 || result.Data == null)
            return BadRequest(result);

        return File(result.Data, "application/zip", $"skill-{skillId}.zip");
    }
}
