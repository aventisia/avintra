namespace WorkspaceAPIs.Controllers;

[Route("assist/chats/models")]
[ApiController]
[Authorize]
public class HomeChatModelsController : BaseApiController
{
    private readonly ITenantModelProviderService _tenantModelProviderService;

    public HomeChatModelsController(ITenantModelProviderService tenantModelProviderService)
    {
        _tenantModelProviderService = tenantModelProviderService;
    }

    /// <summary>
    /// Retrieves the text models Home chat may offer to the current workspace member.
    /// </summary>
    [HttpGet]
    public async Task<ActionResult<ServiceResponse<IEnumerable<HomeChatModelDto>>>> GetHomeChatModels()
    {
        return ResultHelper(await _tenantModelProviderService.GetHomeChatModelsAsync());
    }
}
