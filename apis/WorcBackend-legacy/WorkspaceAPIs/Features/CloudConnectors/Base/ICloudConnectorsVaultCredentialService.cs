namespace WorkspaceAPIs.Features.CloudConnectors;

public interface ICloudConnectorsVaultCredentialService
{
    /// <summary>
    /// Asynchronously resolves a connector credential and the exact reason when it cannot be used.
    /// </summary>
    /// <param name="credentialName">The name of the credential to resolve.</param>
    /// <returns>A task that represents the asynchronous operation. The task result contains the <see cref="CredentialResolution"/>.</returns>
    Task<CredentialResolution> ResolveVaultCredentialAsync(string credentialName);

    /// <summary>
    /// Resolves the credential an agent tool picked for the agent's space.
    /// </summary>
    /// <param name="credentialId">The identifier of the credential.</param>
    /// <param name="isLentToAgent">Whether the agent may use it for a caller with no access of their own.</param>
    /// <returns>A task that represents the asynchronous operation. The task result contains the <see cref="CredentialResolution"/>.</returns>
    Task<CredentialResolution> ResolveAgentCredentialAsync(Guid credentialId, bool isLentToAgent);
}
