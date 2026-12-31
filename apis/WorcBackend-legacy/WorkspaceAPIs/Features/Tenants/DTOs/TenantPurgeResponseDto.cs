namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Confirms which tenant's vectors the LLM Pipeline purged.
/// </summary>
public class TenantPurgeResponseDto
{
    /// <summary>
    /// Gets or sets the tenant identifier confirmed by the LLM Pipeline.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the number of vector collections cleared for the tenant.
    /// </summary>
    public int CollectionsCleared { get; set; }
}
