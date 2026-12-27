namespace WorkspaceAPIs.Controllers;

[Route("vault-credential/personal")]
[ApiController]
[Authorize]
public class PersonalVaultCredentialController : BaseApiController
{
    private readonly IVaultCredentialService _vaultCredentialService;

    public PersonalVaultCredentialController(IVaultCredentialService vaultCredentialService)
    {
        _vaultCredentialService = vaultCredentialService;
    }

    /// <summary>Deletes a personal vault credential.</summary>
    [HttpDelete("{vaultCredentialId}")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeletePersonalVaultCredential(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.DeletePersonalVaultCredentialAsync(vaultCredentialId));
    }
}
