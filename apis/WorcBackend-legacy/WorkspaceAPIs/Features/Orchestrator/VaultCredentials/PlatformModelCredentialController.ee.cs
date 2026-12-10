namespace WorkspaceAPIs.Controllers;

[Route("vault-credential/platform-model-credential")]
[ApiController]
[Authorize]
public class PlatformModelCredentialController : BaseApiController
{
    private readonly IPlatformVaultCredentialService _platformVaultCredentialService;
    private readonly EnvironmentConfig _environmentConfig;

    public PlatformModelCredentialController(IPlatformVaultCredentialService platformVaultCredentialService, EnvironmentConfig environmentConfig)
    {
        _platformVaultCredentialService = platformVaultCredentialService;
        _environmentConfig = environmentConfig;
    }

    /// <summary>Retrieves the decrypted platform credential of a model provider, for the pipeline's model call only.</summary>
    [HttpGet("{provider}")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<VaultCredentialDto>>> GetPlatformModelCredential(string provider)
    {
        // IMPORTANT NOTE: without a valid model-call token minted for this provider a platform credential must look exactly like a missing one, so a caller cannot learn it exists.
        var isModelCall = await ModelCallTokenHelper.IsValidAsync(
            HttpContext,
            _environmentConfig,
            $"platform:{provider}");

        if (!isModelCall)
        {
            return ResultHelper(ServiceResponse<VaultCredentialDto>.Create("Credential not found.", 404));
        }

        return ResultHelper(await _platformVaultCredentialService.GetPlatformModelCredentialAsync(provider));
    }
}
