namespace WorkspaceAPIs.Controllers;

[Route("platform-vault-credential")]
[ApiController]
[Authorize(Roles = "SA")]
public class PlatformVaultCredentialController : BaseApiController
{
    private readonly IPlatformVaultCredentialService _platformVaultCredentialService;

    public PlatformVaultCredentialController(IPlatformVaultCredentialService platformVaultCredentialService)
    {
        _platformVaultCredentialService = platformVaultCredentialService;
    }

    /// <summary>Retrieves list of platform-level vault credentials.</summary>
    [HttpGet("list")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<VaultCredentialDto>>>> GetPlatformVaultCredentials()
    {
        return ResultHelper(await _platformVaultCredentialService.GetPlatformVaultCredentialsAsync());
    }

    /// <summary>Checks whether a platform-level vault credential name is available.</summary>
    [HttpPost("is-available")]
    public async Task<ActionResult<ServiceResponse<TrueFalseResultDto>>> IsPlatformVaultCredentialNameAvailable([FromBody] CheckAvailabilityDto checkAvailabilityDto)
    {
        return ResultHelper(await _platformVaultCredentialService.IsPlatformVaultCredentialNameAvailableAsync(checkAvailabilityDto));
    }

    /// <summary>Inserts a new platform-level vault credential.</summary>
    [HttpPost]
    public async Task<ActionResult<ServiceResponse<VaultCredentialDto>>> InsertPlatformVaultCredential([FromBody] VaultCredentialDto vaultCredentialDto)
    {
        return ResultHelper(await _platformVaultCredentialService.InsertPlatformVaultCredentialAsync(vaultCredentialDto));
    }

    /// <summary>Updates an existing platform-level vault credential.</summary>
    [HttpPut]
    public async Task<ActionResult<ServiceResponse<VaultCredentialDto>>> UpdatePlatformVaultCredential([FromBody] VaultCredentialDto vaultCredentialDto)
    {
        return ResultHelper(await _platformVaultCredentialService.UpdatePlatformVaultCredentialAsync(vaultCredentialDto));
    }

    /// <summary>Deletes an existing platform-level vault credential.</summary>
    [HttpDelete("{vaultCredentialId}")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeletePlatformVaultCredential(Guid vaultCredentialId)
    {
        return ResultHelper(await _platformVaultCredentialService.DeletePlatformVaultCredentialAsync(vaultCredentialId));
    }
}
