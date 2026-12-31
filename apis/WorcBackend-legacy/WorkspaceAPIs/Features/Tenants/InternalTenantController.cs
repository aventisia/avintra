namespace WorkspaceAPIs.Controllers;

[Route("internal")]
[ApiController]
public class InternalTenantController : BaseApiController
{
    private readonly ITenantPurgeService _tenantPurgeService;

    public InternalTenantController(ITenantPurgeService tenantPurgeService)
    {
        _tenantPurgeService = tenantPurgeService;
    }

    /// <summary>
    /// Purges all Workspace data for the tenant identified by the service token.
    /// </summary>
    [AllowTenantPurge]
    [HttpDelete("tenant")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteTenant([FromBody] TenantPurgeRequestDto tenantPurgeRequestDto)
    {
        if (!Guid.TryParse(User.FindFirstValue(TenantPurgeTokenUtil.TenantIdClaim), out var tokenTenantId) ||
            tokenTenantId != tenantPurgeRequestDto.TenantId)
        {
            return ResultHelper(ServiceResponse<bool>.Create("Tenant purge token does not match target tenant", 403));
        }

        return ResultHelper(await _tenantPurgeService.PurgeTenantAsync(tenantPurgeRequestDto.TenantId));
    }
}
