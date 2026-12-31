namespace AccountsAPIs.Services;

/// <summary>
/// Permanently removes tenant-owned data and marks the tenant record Deleted.
/// </summary>
public interface ITenantPermanentDeletionService
{
    /// <summary>
    /// Deletes all tenant-related data, keeps the tenant record, and marks it Deleted with the _deleted name.
    /// When dueAsOf is provided, only purges an Archived tenant whose deletion grace period has elapsed by then.
    /// </summary>
    Task<bool> PurgeTenantDataAsync(Guid tenantId, DateTimeOffset? dueAsOf = null);
}
