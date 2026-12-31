namespace WorkspaceAPIs.Controllers;

[Route("vault-credential")]
[ApiController]
[Authorize]
public class VaultCredentialController : BaseApiController
{
    private const string CredentialWriterRoles = "TA,OM,TD";

    private readonly IVaultCredentialService _vaultCredentialService;
    private readonly EnvironmentConfig _environmentConfig;

    public VaultCredentialController(IVaultCredentialService vaultCredentialService, EnvironmentConfig environmentConfig)
    {
        _vaultCredentialService = vaultCredentialService;
        _environmentConfig = environmentConfig;
    }

    /// <summary>Retrieves list of vault credentials.</summary>
    [HttpGet("list")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<VaultCredentialDto>>>> GetVaultCredentials()
    {
        return ResultHelper(await _vaultCredentialService.GetAllVaultCredentialsAsync(true));
    }

    /// <summary>Retrieves vault credentials shared with the current user.</summary>
    [HttpGet("list/shared")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<VaultCredentialDto>>>> GetSharedVaultCredentials()
    {
        return ResultHelper(await _vaultCredentialService.GetAllVaultCredentialsAsync(false));
    }

    /// <summary>Checks whether a vault credential name is available.</summary>
    [HttpPost("is-available")]
    public async Task<ActionResult<ServiceResponse<TrueFalseResultDto>>> IsVaultCredentialNameAvailable([FromBody] CheckAvailabilityDto checkAvailabilityDto)
    {
        return ResultHelper(await _vaultCredentialService.IsVaultCredentialNameAvailableAsync(checkAvailabilityDto));
    }

    /// <summary>Retrieves vault credentials as selectable options, limited to those the given agent may use.</summary>
    [HttpGet("option-to-select")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<VaultCredentialSelectOption>>>> GetSelectableVaultCredentialOptions(VaultCredentialTypesEnum? type, [FromQuery] Guid? flowId, [FromQuery] bool applicationAccess)
    {
        return ResultHelper(await _vaultCredentialService.GetSelectableVaultCredentialOptionsAsync(type, flowId, applicationAccess));
    }

    /// <summary>Retrieves a vault credential by its ID.</summary>
    [HttpGet("{vaultCredentialId}")]
    public async Task<ActionResult<ServiceResponse<VaultCredentialDto>>> GetVaultCredentialById(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.GetVaultCredentialByIdAsync(vaultCredentialId));
    }

    /// <summary>Retrieves a vault credential by its name.</summary>
    [HttpGet("by-name/{vaultCredentialName}")]
    public async Task<ActionResult<ServiceResponse<VaultCredentialDto>>> GetVaultCredentialByName(string vaultCredentialName)
    {
        return ResultHelper(await _vaultCredentialService.GetVaultCredentialByNameAsync(vaultCredentialName));
    }

    /// <summary>Insert a new vault credential.</summary>
    [HttpPost]
    [Authorize(Roles = CredentialWriterRoles)]
    public async Task<ActionResult<ServiceResponse<VaultCredentialDto>>> CreateVaultCredential([FromBody] VaultCredentialDto vaultCredentialDto)
    {
        return ResultHelper(await _vaultCredentialService.CreateVaultCredentialAsync(vaultCredentialDto));
    }

    /// <summary>Updates an existing vault credential.</summary>
    [HttpPut]
    [Authorize(Roles = CredentialWriterRoles)]
    public async Task<ActionResult<ServiceResponse<VaultCredentialDto>>> UpdateVaultCredential([FromBody] VaultCredentialDto vaultCredentialDto)
    {
        return ResultHelper(await _vaultCredentialService.UpdateVaultCredentialAsync(vaultCredentialDto));
    }

    /// <summary>Deletes an existing vault credential.</summary>
    [HttpDelete("{vaultCredentialId}")]
    [Authorize(Roles = CredentialWriterRoles)]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteVaultCredential(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.DeleteVaultCredentialAsync(vaultCredentialId));
    }

    /// <summary>Deletes multiple vault credentials by their IDs.</summary>
    [HttpPost("delete-multiple")]
    [Authorize(Roles = CredentialWriterRoles)]
    public async Task<ActionResult<ServiceResponse<int>>> DeleteVaultCredentials([FromBody] List<Guid> vaultCredentialIds)
    {
        return ResultHelper(await _vaultCredentialService.DeleteVaultCredentialsAsync(vaultCredentialIds));
    }

    /// <summary>Retrieves a vault credential with decrypted values by its ID.</summary>
    [HttpGet("decrypted-data/{vaultCredentialId}")]
    public async Task<ActionResult<ServiceResponse<VaultCredentialDto>>> GetVaultCredentialDetail(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.GetVaultCredentialDetailAsync(vaultCredentialId));
    }

    /// <summary>Retrieves a vault credential with decrypted values by its name.</summary>
    [HttpGet("decrypted-data/by-name/{vaultCredentialName}")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<VaultCredentialDto>>> GetVaultCredentialDetailByName(string vaultCredentialName)
    {
        // IMPORTANT NOTE: without a valid model-call token a tenant-level credential must look exactly like a missing name, so a caller cannot learn it exists.
        var authorization = await ModelCallTokenHelper.ResolveTenantAuthorizationAsync(
            HttpContext,
            _environmentConfig,
            vaultCredentialName);

        return ResultHelper(await _vaultCredentialService.GetVaultCredentialDetailByNameAsync(
            vaultCredentialName,
            authorization.TenantAccess,
            authorization.Provider,
            authorization.Model,
            authorization.Capability));
    }

    /// <summary>Creates a Corsair OAuth connect link for a vault credential.</summary>
    [HttpPost("{vaultCredentialId}/connect-link")]
    [Authorize(Roles = CredentialWriterRoles)]
    public async Task<ActionResult<ServiceResponse<CorsairConnectLink>>> CreateOAuthConnectLink(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.CreateOAuthConnectLinkAsync(vaultCredentialId));
    }

    /// <summary>Retrieves the Corsair OAuth connection status for a vault credential.</summary>
    [HttpGet("{vaultCredentialId}/oauth-status")]
    public async Task<ActionResult<ServiceResponse<CorsairConnectionStatus>>> GetOAuthConnectionStatus(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.GetOAuthConnectionStatusAsync(vaultCredentialId));
    }

    /// <summary>Tests a vault credential connection.</summary>
    [HttpPost("{vaultCredentialId}/connection-test")]
    [Authorize(Roles = CredentialWriterRoles)]
    public async Task<ActionResult<ServiceResponse<CorsairCredentialTestResult>>> TestCredentialConnection(Guid vaultCredentialId)
    {
        return ResultHelper(await _vaultCredentialService.TestCredentialConnectionAsync(vaultCredentialId));
    }
}
