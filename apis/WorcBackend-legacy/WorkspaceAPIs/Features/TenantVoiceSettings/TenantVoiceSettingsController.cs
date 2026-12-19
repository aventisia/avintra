namespace WorkspaceAPIs.Controllers;

[Route("tenant-voice-settings")]
[ApiController]
[Authorize]
public class TenantVoiceSettingsController : BaseApiController
{
    private readonly ITenantVoiceSettingsService _tenantVoiceSettingsService;

    public TenantVoiceSettingsController(ITenantVoiceSettingsService tenantVoiceSettingsService)
    {
        _tenantVoiceSettingsService = tenantVoiceSettingsService;
    }

    /// <summary>
    /// Retrieves the effective Home chat voice settings for the current workspace member.
    /// </summary>
    [HttpGet]
    public async Task<ActionResult<ServiceResponse<TenantVoiceSettingsDto>>> GetVoiceSettings()
    {
        return ResultHelper(await _tenantVoiceSettingsService.GetVoiceSettingsAsync());
    }

    /// <summary>
    /// Saves the workspace's Home chat voice settings. Tenant admins only.
    /// </summary>
    [HttpPut]
    [Authorize(Roles = "TA")]
    public async Task<ActionResult<ServiceResponse<TenantVoiceSettingsDto>>> SaveVoiceSettings([FromBody] TenantVoiceSettingsUpdateDto updateDto)
    {
        return ResultHelper(await _tenantVoiceSettingsService.SaveVoiceSettingsAsync(updateDto));
    }
}
