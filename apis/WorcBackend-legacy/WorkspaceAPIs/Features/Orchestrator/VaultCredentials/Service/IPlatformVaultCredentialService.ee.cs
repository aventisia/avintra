namespace WorkspaceAPIs.Services;

public interface IPlatformVaultCredentialService
{
    /// <summary>Retrieves the platform-level vault credentials without their secrets.</summary>
    Task<ServiceResponse<IEnumerable<VaultCredentialDto>>> GetPlatformVaultCredentialsAsync();

    /// <summary>Checks whether a name is free across every platform credential.</summary>
    Task<ServiceResponse<TrueFalseResultDto>> IsPlatformVaultCredentialNameAvailableAsync(CheckAvailabilityDto checkAvailabilityDto);

    /// <summary>Validates, encrypts and stores a new platform-level vault credential through AccountsAPIs.</summary>
    Task<ServiceResponse<VaultCredentialDto>> InsertPlatformVaultCredentialAsync(VaultCredentialDto vaultCredentialDto);

    /// <summary>Updates a platform-level vault credential through AccountsAPIs.</summary>
    Task<ServiceResponse<VaultCredentialDto>> UpdatePlatformVaultCredentialAsync(VaultCredentialDto vaultCredentialDto);

    /// <summary>Deletes a platform-level vault credential through AccountsAPIs.</summary>
    Task<ServiceResponse<bool>> DeletePlatformVaultCredentialAsync(Guid vaultCredentialId);

    /// <summary>Retrieves the decrypted platform credential of a model provider for a model call.</summary>
    Task<ServiceResponse<VaultCredentialDto>> GetPlatformModelCredentialAsync(string provider);
}
