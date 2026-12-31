namespace AccountsAPIs.Jobs;

[DisallowConcurrentExecution]
public class ArchiveInactiveTenantsJob : IJob
{
    private readonly IUnitOfWork _unitOfWork;
    private readonly IServiceScopeFactory _serviceScopeFactory;
    private readonly ILogger<ArchiveInactiveTenantsJob> _logger;

    public ArchiveInactiveTenantsJob(
        IUnitOfWork unitOfWork,
        IServiceScopeFactory serviceScopeFactory,
        ILogger<ArchiveInactiveTenantsJob> logger)
    {
        _unitOfWork = unitOfWork;
        _serviceScopeFactory = serviceScopeFactory;
        _logger = logger;
    }

    public async Task Execute(IJobExecutionContext context)
    {
        try
        {
            var now = DateTimeOffset.UtcNow;
            await ArchiveInactiveTenantsAsync(now);
            await PermanentlyDeleteDueTenantsAsync(now);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "An error occurred while archiving inactive tenants.");
        }
    }

    private async Task ArchiveInactiveTenantsAsync(DateTimeOffset now)
    {
        var oneYearCutoff = TenantsTableHelpers.GetInactivityCutoff(now, false);
        var longestCutoff = TenantsTableHelpers.GetInactivityCutoff(now, true);

        var candidates = await _unitOfWork.TenantRepo
            .GetByConditionAsync(t =>
                !t.IsDefault &&
                t.IsEditable &&
                !t.IsDisabled &&
                t.ArchiveStatus == TenantArchiveStatusEnum.Active &&
                t.CreatedOn <= oneYearCutoff &&
                t.LastModifiedOn <= oneYearCutoff)
            .ToListAsync();

        if (candidates.Count == 0)
        {
            _logger.LogInformation("Archive inactive tenants finished: no eligible tenants.");
            return;
        }

        var candidateIds = candidates.Select(t => t.Id).ToList();

        var activeSubscriptions = await _unitOfWork.TenantSubscriptionRepo
            .GetByConditionAsync(s => s.IsActive && candidateIds.Contains(s.TenantId))
            .Include(s => s.Plan)
            .ToListAsync();

        var paidTenantIds = activeSubscriptions
            .GroupBy(s => s.TenantId)
            .Where(g => g.Any(TenantsTableHelpers.IsPaidSubscription))
            .Select(g => g.Key)
            .ToHashSet();

        var tenantUsers = await _unitOfWork.AccountUserRepo
            .GetByConditionAsync(u => u.TenantId != null && candidateIds.Contains(u.TenantId.Value))
            .Select(u => new { u.Id, TenantId = u.TenantId!.Value })
            .ToListAsync();

        var tenantUserIds = tenantUsers.Select(u => u.Id).ToList();

        var activeSessionLastUsed = tenantUserIds.Count == 0
            ? new Dictionary<Guid, DateTimeOffset>()
            : await _unitOfWork.ActiveSessionRepo
                .GetByConditionAsync(w => tenantUserIds.Contains(w.UserId) && w.LastRefreshOn >= longestCutoff)
                .GroupBy(g => g.UserId)
                .Select(g => new { UserId = g.Key, LastUsed = g.Max(x => x.LastRefreshOn) })
                .ToDictionaryAsync(td => td.UserId, td => td.LastUsed);

        var sessionLogLastUsed = tenantUserIds.Count == 0
            ? new Dictionary<Guid, DateTimeOffset>()
            : await _unitOfWork.SessionLogRepo
                .GetByConditionAsync(w => tenantUserIds.Contains(w.UserId) && w.SessionTerminatedOn >= longestCutoff)
                .GroupBy(g => g.UserId)
                .Select(g => new { UserId = g.Key, LastUsed = g.Max(x => x.SessionTerminatedOn) })
                .ToDictionaryAsync(td => td.UserId, td => td.LastUsed);

        var sessionActivityByTenant = new Dictionary<Guid, List<DateTimeOffset>>();
        foreach (var tenantUser in tenantUsers)
        {
            if (!sessionActivityByTenant.TryGetValue(tenantUser.TenantId, out var activity))
            {
                activity = new List<DateTimeOffset>();
                sessionActivityByTenant[tenantUser.TenantId] = activity;
            }

            if (activeSessionLastUsed.TryGetValue(tenantUser.Id, out var activeLastUsed))
                activity.Add(activeLastUsed);

            if (sessionLogLastUsed.TryGetValue(tenantUser.Id, out var logLastUsed))
                activity.Add(logLastUsed);
        }

        var archivedCount = 0;
        var skippedCount = 0;

        foreach (var tenant in candidates)
        {
            var cutoff = TenantsTableHelpers.GetInactivityCutoff(now, paidTenantIds.Contains(tenant.Id));

            var lastActivity = tenant.CreatedOn > tenant.LastModifiedOn
                ? tenant.CreatedOn
                : tenant.LastModifiedOn;

            if (sessionActivityByTenant.TryGetValue(tenant.Id, out var activity))
            {
                foreach (var activityTimestamp in activity)
                {
                    if (activityTimestamp > lastActivity)
                        lastActivity = activityTimestamp;
                }
            }

            if (lastActivity > cutoff) continue;

            if (await TryArchiveTenantAsync(tenant, now))
                archivedCount++;
            else
                skippedCount++;
        }

        _logger.LogInformation(
            "Archive inactive tenants finished: {ArchivedTenants} tenants archived, {SkippedTenants} skipped.",
            archivedCount,
            skippedCount);
    }

    private async Task PermanentlyDeleteDueTenantsAsync(DateTimeOffset now)
    {
        var deletionCutoff = now.AddDays(-TenantsTableHelpers.DeletionGracePeriodDays);

        var dueTenants = await _unitOfWork.TenantRepo
            .GetByConditionAsync(t =>
                !t.IsDefault &&
                t.IsEditable &&
                t.ArchiveStatus == TenantArchiveStatusEnum.Archived &&
                t.ArchivedOn != null &&
                t.ArchivedOn <= deletionCutoff)
            .ToListAsync();

        if (dueTenants.Count == 0)
        {
            _logger.LogInformation("Permanent deletion of archived tenants finished: no eligible tenants.");
            return;
        }

        var deletedCount = 0;
        var failedCount = 0;

        foreach (var tenant in dueTenants)
        {
            if (await TryPermanentlyDeleteTenantAsync(tenant.Id, now))
                deletedCount++;
            else
                failedCount++;
        }

        _logger.LogInformation(
            "Permanent deletion of archived tenants finished: {DeletedTenants} tenants deleted, {FailedTenants} failed.",
            deletedCount,
            failedCount);
    }

    private async Task<bool> TryArchiveTenantAsync(Tenant tenant, DateTimeOffset archivedOn)
    {
        try
        {
            // IMPORTANT NOTE: each tenant gets its own DbContext, so the unsaved changes of a failed tenant are never replayed with the next one.
            await using var scope = _serviceScopeFactory.CreateAsyncScope();
            var unitOfWork = scope.ServiceProvider.GetRequiredService<IUnitOfWork>();
            var emailService = scope.ServiceProvider.GetRequiredService<IEmailService>();
            var environmentConfig = scope.ServiceProvider.GetRequiredService<EnvironmentConfig>();

            tenant.ArchiveStatus = TenantArchiveStatusEnum.Archived;
            tenant.ArchivedOn = archivedOn;
            tenant.LastModifiedOn = archivedOn;
            unitOfWork.TenantRepo.Update(tenant);

            var saved = false;
            await unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                saved = await unitOfWork.SaveAsync();
                if (!saved) return;

                await TenantsTableHelpers.TerminateTenantUserSessionsAsync(unitOfWork, tenant.Id);
            });

            if (saved)
            {
                try
                {
                    await TenantsTableHelpers.SendArchiveDeletionNoticeAsync(
                        unitOfWork,
                        emailService,
                        environmentConfig,
                        _logger,
                        tenant.Id,
                        tenant.Name,
                        archivedOn);
                }
                catch (Exception ex)
                {
                    _logger.LogError(ex, "Failed to send archive deletion notice for tenant {TenantId}.", tenant.Id);
                }
            }

            return saved;
        }
        // IMPORTANT NOTE: an admin edit or another job run can change the tenant between the scan and the write; the row Version rejects the stale update and that edit wins.
        catch (DbUpdateConcurrencyException)
        {
            return false;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to archive inactive tenant {TenantId}.", tenant.Id);
            return false;
        }
    }

    private async Task<bool> TryPermanentlyDeleteTenantAsync(Guid tenantId, DateTimeOffset now)
    {
        try
        {
            // IMPORTANT NOTE: each tenant gets its own DbContext, so the unsaved changes of a failed tenant are never replayed with the next one.
            await using var scope = _serviceScopeFactory.CreateAsyncScope();
            var permanentDeletionService = scope.ServiceProvider.GetRequiredService<ITenantPermanentDeletionService>();

            return await permanentDeletionService.PurgeTenantDataAsync(tenantId, now);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to permanently delete tenant {TenantId}.", tenantId);
            return false;
        }
    }
}
