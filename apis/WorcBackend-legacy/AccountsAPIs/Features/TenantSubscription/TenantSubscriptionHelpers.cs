namespace AccountsAPIs.Helpers;

/// <summary>
/// Shared downgrade-fit rules for tenant subscription mutations and paid activation.
/// </summary>
public static class TenantSubscriptionHelpers
{
    /// <summary>
    /// Advisory lock key shared by subscription, billing, and space writes for one tenant.
    /// </summary>
    public static string TenantPlanLockKey(Guid tenantId) => $"tenant-billing:{tenantId}";

    /// <summary>
    /// Loads every active subscription for the tenant with its plan for downgrade-fit checks.
    /// </summary>
    public static async Task<List<TenantSubscription>> GetActiveSubscriptionsForFitAsync(IUnitOfWork unitOfWork, Guid tenantId)
    {
        return await unitOfWork.TenantSubscriptionRepo
            .GetByConditionAsync(w => w.IsActive && w.TenantId == tenantId)
            .Include(i => i.Plan)
            .ToListAsync();
    }

    /// <summary>
    /// Returns a refusal message when the target plan reduces a limit below current tenant usage.
    /// </summary>
    // IMPORTANT NOTE: space creation and subscription writes share TenantPlanLockKey, but file
    // uploads live in WorkspaceAPIs and cannot take this AccountsAPIs lock, so storage can still
    // change while a downgrade is checked; paid activations re-check usage before switching plans.
    public static async Task<string?> GetDowngradeLimitErrorAsync(
        IUnitOfWork unitOfWork,
        IAzureBlobStorageService azureBlobStorageService,
        Guid tenantId,
        string containerName,
        IReadOnlyCollection<TenantSubscription> currentSubscriptions,
        SubscriptionPlan targetPlan)
    {
        if (!IsSmallerPlan(currentSubscriptions, targetPlan))
            return null;

        double? spacesUsed = null;
        if (targetPlan.MaxSpaces > 0)
        {
            spacesUsed = await unitOfWork.SpaceRepo
                .GetByConditionAsync(s => s.TenantId == tenantId)
                .CountAsync();
        }

        double? storageUsedMB = null;
        if (targetPlan.StorageLimitMB > 0)
        {
            var sizeInBytes = await azureBlobStorageService.GetContainerSizeAsync(containerName);
            storageUsedMB = Math.Ceiling((double)sizeInBytes / (1024 * 1024));
        }

        var exceeded = new List<string>();
        if (spacesUsed.HasValue && spacesUsed.Value > targetPlan.MaxSpaces)
            exceeded.Add($"Spaces {spacesUsed.Value}/{targetPlan.MaxSpaces}");
        if (storageUsedMB.HasValue && storageUsedMB.Value > targetPlan.StorageLimitMB)
            exceeded.Add($"Storage {storageUsedMB.Value:0}/{targetPlan.StorageLimitMB} MB");

        if (exceeded.Count == 0)
            return null;

        return $"{targetPlan.Name} plan limits exceeded: {string.Join(", ", exceeded)}. Delete enough spaces and files to fit, then try again.";
    }

    /// <summary>
    /// Deactivates every active subscription except the kept one and resets Starter credits.
    /// </summary>
    // IMPORTANT NOTE: must run inside a transaction that already holds TenantPlanLockKey for the tenant.
    public static async Task DeactivateActiveSubscriptionsAsync(
        IUnitOfWork unitOfWork,
        Guid tenantId,
        Guid keepSubscriptionId,
        Guid actorUserId)
    {
        var activeSubscriptions = await unitOfWork.TenantSubscriptionRepo
            .GetByConditionAsync(w => w.TenantId == tenantId && w.IsActive && w.Id != keepSubscriptionId)
            .Include(i => i.Plan)
            .ToListAsync();

        foreach (var activeSubscription in activeSubscriptions)
        {
            activeSubscription.IsActive = false;
            activeSubscription.PendingPlanId = null;
            activeSubscription.PendingFrequency = null;
            activeSubscription.LastModifiedByUserId = actorUserId;
            unitOfWork.TenantSubscriptionRepo.Update(activeSubscription);

            if (activeSubscription.Plan?.Type != SubscriptionPlanTypeEnum.Starter)
                continue;

            var tenantCredit = await unitOfWork.TenantCreditRepo
                .GetByConditionAsync(c => c.TenantId == tenantId && c.SubscriptionId == activeSubscription.Id)
                .FirstOrDefaultAsync();
            if (tenantCredit != null)
            {
                tenantCredit.AvailableCredits = 0;
                tenantCredit.LastModifiedByUserId = actorUserId;
                unitOfWork.TenantCreditRepo.Update(tenantCredit);
            }
        }
    }

    /// <summary>
    /// Activates the target subscription when the target plan fits current tenant usage.
    /// </summary>
    /// <returns>A refusal message when usage exceeds the target plan limits; otherwise null.</returns>
    // IMPORTANT NOTE: must run inside a transaction that already holds TenantPlanLockKey for the tenant.
    public static async Task<string?> ActivateSubscriptionAsync(
        IUnitOfWork unitOfWork,
        IAzureBlobStorageService azureBlobStorageService,
        Guid tenantId,
        string containerName,
        TenantSubscription targetSubscription,
        SubscriptionPlan targetPlan,
        DateTimeOffset nextBillingDate,
        Guid actorUserId)
    {
        var activeSubscriptions = await GetActiveSubscriptionsForFitAsync(unitOfWork, tenantId);
        var downgradeLimitError = await GetDowngradeLimitErrorAsync(
            unitOfWork,
            azureBlobStorageService,
            tenantId,
            containerName,
            activeSubscriptions,
            targetPlan);
        if (downgradeLimitError != null)
            return downgradeLimitError;

        await DeactivateActiveSubscriptionsAsync(unitOfWork, tenantId, targetSubscription.Id, actorUserId);

        targetSubscription.NextBillingDate = new DateTimeOffset(nextBillingDate.Date, TimeSpan.Zero);
        targetSubscription.IsActive = true;
        targetSubscription.Status = SubscriptionStatusTypesEnum.Active;
        targetSubscription.MaxPublishedItems = 0;
        targetSubscription.LastModifiedByUserId = actorUserId;
        unitOfWork.TenantSubscriptionRepo.Update(targetSubscription);

        await unitOfWork.SaveAsync();
        return null;
    }

    private static bool IsSmallerPlan(IReadOnlyCollection<TenantSubscription> currentSubscriptions, SubscriptionPlan targetPlan)
    {
        if (currentSubscriptions.Count == 0)
            return IsReducedLimit(0, targetPlan.MaxSpaces)
                || IsReducedLimit(0, targetPlan.StorageLimitMB);

        return currentSubscriptions.Any(currentSubscription =>
        {
            var currentPlan = currentSubscription.Plan;
            var maxSpaces = currentPlan?.MaxSpaces ?? currentSubscription.MaxSpaces;
            var storageLimitMB = currentPlan?.StorageLimitMB ?? currentSubscription.StorageLimitMB;

            return IsReducedLimit(maxSpaces, targetPlan.MaxSpaces)
                || IsReducedLimit(storageLimitMB, targetPlan.StorageLimitMB);
        });
    }

    private static bool IsReducedLimit(int currentLimit, int targetLimit)
    {
        return targetLimit > 0 && (currentLimit <= 0 || targetLimit < currentLimit);
    }
}
