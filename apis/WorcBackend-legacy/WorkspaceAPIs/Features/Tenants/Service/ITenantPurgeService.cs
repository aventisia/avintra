namespace WorkspaceAPIs.Services;

public interface ITenantPurgeService
{
    /// <summary>
    /// Permanently removes all Workspace data, mirrored Corsair credentials, and Qdrant vectors for a tenant.
    /// </summary>
    /// <param name="tenantId">The tenant identifier to purge.</param>
    /// <param name="actingUserId">The caller who receives platform skill folders created or modified by the tenant's users, when available.</param>
    /// <returns>A task whose result indicates whether every store was purged.</returns>
    Task<ServiceResponse<bool>> PurgeTenantAsync(Guid tenantId, Guid? actingUserId = null);
}
