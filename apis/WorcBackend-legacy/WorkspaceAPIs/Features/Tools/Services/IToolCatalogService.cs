namespace WorkspaceAPIs.Services;

/// <summary>
/// Provides read access to the tool catalogue available to the current user.
/// </summary>
public interface IToolCatalogService
{
    /// <summary>
    /// Gets the platform, personal, shared and tenant-wide tools the current user can use.
    /// </summary>
    /// <param name="flowId">The agent the tools are for; when set, restricted custom tools the agent is not assigned to are left out.</param>
    Task<ServiceResponse<IEnumerable<UsableToolDto>>> GetUsableToolsAsync(Guid? flowId = null);

    /// <summary>
    /// Gets the operations exposed by a usable tool, together with the credential type required to invoke it.
    /// </summary>
    Task<ServiceResponse<UsableToolOperationsDto>> GetUsableToolOperationsAsync(Guid toolId);

    /// <summary>
    /// Gets the usable tools together with their enriched operations in a single payload.
    /// </summary>
    /// <param name="flowId">The agent the tools are for; when set, restricted custom tools the agent is not assigned to are left out.</param>
    Task<ServiceResponse<IEnumerable<UsableToolCatalogItemDto>>> GetUsableToolCatalogAsync(Guid? flowId = null);

    /// <summary>
    /// Gets all platform's default tools available to the current tenant.
    /// </summary>
    Task<ServiceResponse<IEnumerable<ToolDto>>> GetPlatformToolsAsync();

    /// <summary>
    /// Gets every library tool with its platform-wide on/off state, for the super admin.
    /// </summary>
    Task<ServiceResponse<IEnumerable<ToolDto>>> GetGlobalPlatformToolsAsync();
}
