namespace AccountsAPIs.Services;

public interface IPlatformVaultCredentialService
{
    /// <summary>Inserts a new platform vault credential.</summary>
    Task<ServiceResponse<PlatformVaultCredentialDto>> InsertPlatformVaultCredentialAsync(PlatformVaultCredentialDto platformVaultCredentialDto);

    /// <summary>Updates an existing platform vault credential.</summary>
    Task<ServiceResponse<PlatformVaultCredentialDto>> UpdatePlatformVaultCredentialAsync(PlatformVaultCredentialDto platformVaultCredentialDto);

    /// <summary>Deletes an existing platform vault credential.</summary>
    Task<ServiceResponse<bool>> DeletePlatformVaultCredentialAsync(Guid platformVaultCredentialId);
}
