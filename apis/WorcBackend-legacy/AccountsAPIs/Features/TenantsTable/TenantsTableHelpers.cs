namespace AccountsAPIs.Helpers;

/// <summary>
/// Shared rules and session cleanup for tenant archiving.
/// </summary>
public static class TenantsTableHelpers
{
    /// <summary>
    /// Sign-in and session-refresh refusal for users of an archived tenant.
    /// </summary>
    public const string ArchivedTenantMessage = "Your organization's account has been archived. Please contact your support administrator.";

    /// <summary>
    /// Returns the inactivity cutoff for the tenant's plan: 1 year for Starter and 1 year and 1 month for paid plans.
    /// </summary>
    public static DateTimeOffset GetInactivityCutoff(DateTimeOffset now, bool isPaidSubscription)
    {
        return isPaidSubscription
            ? now.AddYears(-1).AddMonths(-1)
            : now.AddYears(-1);
    }

    /// <summary>
    /// Returns whether the active subscription is on a plan with a price above zero.
    /// </summary>
    public static bool IsPaidSubscription(TenantSubscription? subscription)
    {
        return subscription?.IsActive == true
            && subscription.Status == SubscriptionStatusTypesEnum.Active
            && subscription.Plan?.Price > 0;
    }

    /// <summary>
    /// Ends every active session of the tenant's users, recording a session log for each.
    /// </summary>
    public static async Task TerminateTenantUserSessionsAsync(IUnitOfWork unitOfWork, Guid tenantId)
    {
        var tenantUserIds = await unitOfWork.AccountUserRepo
            .GetByConditionAsync(w => w.TenantId == tenantId)
            .Select(u => u.Id)
            .ToListAsync();

        if (tenantUserIds.Count == 0) return;

        var activeSessions = await unitOfWork.ActiveSessionRepo
            .GetByConditionAsync(w => tenantUserIds.Contains(w.UserId))
            .ToListAsync();

        if (activeSessions.Count == 0) return;

        var terminatedOn = DateTimeOffset.UtcNow;
        var sessionLogs = activeSessions.Select(session =>
        {
            var sessionLog = session.Adapt<SessionLog>();
            // IMPORTANT NOTE: the tenant list reads SessionTerminatedOn as sign-in activity, so an expired session keeps its last refresh time.
            var hasExpired = session.SessionExpiresOn <= terminatedOn;
            sessionLog.SessionTerminatedOn = hasExpired ? session.LastRefreshOn : terminatedOn;
            sessionLog.HowSessionEnded = hasExpired
                ? TerminateSessionReasonsEnum.SessionHasExpired
                : TerminateSessionReasonsEnum.SessionTerminatedByUser;
            return sessionLog;
        }).ToList();

        await unitOfWork.SessionLogRepo.InsertAsync(sessionLogs);
        unitOfWork.ActiveSessionRepo.Delete(activeSessions);
        await unitOfWork.SaveAsync();
    }
}
