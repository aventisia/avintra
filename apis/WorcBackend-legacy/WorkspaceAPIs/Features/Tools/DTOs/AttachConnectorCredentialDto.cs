namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Attaches an existing vault credential to a connector.
/// </summary>
public class AttachConnectorCredentialDto
{
    /// <summary>
    /// Gets or sets the vault credential identifier.
    /// </summary>
    [RequiredGuid]
    public Guid CredentialId { get; set; }
}
