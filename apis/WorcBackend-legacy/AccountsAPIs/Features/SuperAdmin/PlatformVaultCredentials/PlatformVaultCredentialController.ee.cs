namespace AccountsAPIs.Controllers;

[Route("sa/platform-vault-credential")]
[ApiController]
[Authorize(Roles = "SA")]
public class PlatformVaultCredentialController : BaseApiController
{
    private readonly IPlatformVaultCredentialService _platformVaultCredentialService;

    public PlatformVaultCredentialController(IPlatformVaultCredentialService platformVaultCredentialService)
    {
        _platformVaultCredentialService = platformVaultCredentialService;
    }

    /// <summary>Inserts a new platform vault credential.</summary>
    [HttpPost]
    public async Task<ActionResult<ServiceResponse<PlatformVaultCredentialDto>>> InsertPlatformVaultCredential([FromBody] PlatformVaultCredentialDto platformVaultCredentialDto)
    {
        return ResultHelper(await _platformVaultCredentialService.InsertPlatformVaultCredentialAsync(platformVaultCredentialDto));
    }

    /// <summary>Updates an existing platform vault credential.</summary>
    [HttpPut]
    public async Task<ActionResult<ServiceResponse<PlatformVaultCredentialDto>>> UpdatePlatformVaultCredential([FromBody] PlatformVaultCredentialDto platformVaultCredentialDto)
    {
        return ResultHelper(await _platformVaultCredentialService.UpdatePlatformVaultCredentialAsync(platformVaultCredentialDto));
    }

    /// <summary>Deletes an existing platform vault credential.</summary>
    [HttpDelete("{platformVaultCredentialId}")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeletePlatformVaultCredential(Guid platformVaultCredentialId)
    {
        return ResultHelper(await _platformVaultCredentialService.DeletePlatformVaultCredentialAsync(platformVaultCredentialId));
    }
}
