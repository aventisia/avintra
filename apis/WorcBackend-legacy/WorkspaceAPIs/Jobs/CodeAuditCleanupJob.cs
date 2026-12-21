namespace WorkspaceAPIs.Jobs
{
    /// <summary>
    /// Removes code audit entries older than each workspace's retention period.
    /// </summary>
    public class CodeAuditCleanupJob : IJob
    {
        private readonly WorkspaceDbContext _workspaceDbContext;
        private readonly ILogger<CodeAuditCleanupJob> _logger;

        public CodeAuditCleanupJob(
            WorkspaceDbContext workspaceDbContext,
            ILogger<CodeAuditCleanupJob> logger)
        {
            _workspaceDbContext = workspaceDbContext;
            _logger = logger;
        }

        public async Task Execute(IJobExecutionContext context)
        {
            var now = DateTimeOffset.UtcNow;

            try
            {
                var settings = await _workspaceDbContext.CodeAuditSettings
                    .IgnoreQueryFilters()
                    .AsNoTracking()
                    .Select(s => new { s.TenantId, s.RetentionDays })
                    .ToListAsync();

                var tenantIds = await _workspaceDbContext.CodeAuditEntries
                    .IgnoreQueryFilters()
                    .Select(e => e.TenantId)
                    .Distinct()
                    .ToListAsync();

                var retentionByTenant = settings
                    .GroupBy(s => s.TenantId)
                    .ToDictionary(group => group.Key, group => group.First().RetentionDays);

                foreach (var tenantId in tenantIds)
                {
                    try
                    {
                        var retentionDays = retentionByTenant.TryGetValue(tenantId, out var configured)
                            && configured >= CodeAuditHelpers.MinRetentionDays
                            ? configured
                            : CodeAuditHelpers.DefaultRetentionDays;

                        var cutoff = now.AddDays(-retentionDays);
                        await _workspaceDbContext.CodeAuditEntries
                            .IgnoreQueryFilters()
                            .Where(e => e.TenantId == tenantId && e.Timestamp < cutoff)
                            .ExecuteDeleteAsync();
                    }
                    catch (Exception ex)
                    {
                        _logger.LogError(ex, "An error occurred while cleaning up old code audit entries for tenant {TenantId}.", tenantId);
                    }
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "An error occurred while cleaning up old code audit entries.");
            }
        }
    }
}
