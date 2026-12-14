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

    /// <summary>Retrieves the credentials the caller may attach to a personal connector.</summary>
    [HttpGet("selectable")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<SelectOption>>>> GetSelectablePersonalVaultCredentialOptions(VaultCredentialTypesEnum? type)
    {
        return ResultHelper(await _vaultCredentialService.GetSelectablePersonalVaultCredentialOptionsAsync(type));
    }

    /// <summary>Inserts a new personal vault credential.</summary>
    [HttpPost]
    public async Task<ActionResult<ServiceResponse<PersonalVaultCredentialDto>>> InsertPersonalVaultCredential([FromBody] PersonalVaultCredentialDto personalVaultCredentialDto)
    {
        return ResultHelper(await _vaultCredentialService.CreatePersonalVaultCredentialAsync(personalVaultCredentialDto));
    }

    /// <summary>Creates a Corsair OAuth connect link for a personal vault credential.</summary>
    [HttpPost("{vaultCredentialId}/connect-link")]
    public async Task<ActionResult<ServiceResponse<CorsairConnectLink>>> CreatePersonalOAuthConnectLink(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.CreatePersonalOAuthConnectLinkAsync(vaultCredentialId));
    }

    /// <summary>Retrieves the Corsair OAuth connection status for a personal vault credential.</summary>
    [HttpGet("{vaultCredentialId}/oauth-status")]
    public async Task<ActionResult<ServiceResponse<CorsairConnectionStatus>>> GetPersonalOAuthConnectionStatus(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.GetPersonalOAuthConnectionStatusAsync(vaultCredentialId));
    }

    /// <summary>Deletes a personal vault credential.</summary>
    [HttpDelete("{vaultCredentialId}")]
    public async Task<ActionResult<ServiceResponse<bool>>> DeletePersonalVaultCredential(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.DeletePersonalVaultCredentialAsync(vaultCredentialId));
    }
}
