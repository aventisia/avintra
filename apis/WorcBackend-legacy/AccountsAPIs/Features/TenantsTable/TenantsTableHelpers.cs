namespace AccountsAPIs.Helpers;

/// <summary>
/// Shared rules, user provisioning and session cleanup for tenant management.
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

    /// <summary>
    /// Creates a passwordless user in the given tenant with the supplied roles and default space
    /// membership. Returns null on success, or the failure reason.
    /// </summary>
    public static async Task<string?> ProvisionTenantUserAsync(
        UserManager<AccountUser> userManager,
        AccountsDbContext accountsDbContext,
        ILogger logger,
        Guid actingUserId,
        Guid tenantId,
        Guid? centralSpaceId,
        TenantProvisioningUserDto userInput,
        List<string> roleNames)
    {
        var email = userInput.Email.ToLower();

        var emailExists = await userManager.Users.AnyAsync(w => w.Email.ToLower() == email);
        if (emailExists)
            return "This email already exists.";

        if (centralSpaceId == null)
            return "The tenant's Central space was not created.";

        var newUser = new AccountUser
        {
            Id = Guid.NewGuid(),
            FirstName = userInput.FirstName,
            LastName = userInput.LastName,
            Email = email,
            UserName = email,
            TenantId = tenantId,
            EmailConfirmed = false,
            IsDefault = false,
            IsEditable = true,
            CreatedByUserId = actingUserId,
            LastModifiedByUserId = actingUserId
        };

        var createUserResult = await userManager.CreateAsync(newUser);
        if (!createUserResult.Succeeded)
        {
            var errors = string.Join(" ", createUserResult.Errors.Select(e => e.Description));
            return string.IsNullOrWhiteSpace(errors) ? "Failed to create user." : errors;
        }

        try
        {
            var addToRolesResult = await userManager.AddToRolesAsync(newUser, roleNames);
            if (!addToRolesResult.Succeeded)
            {
                logger.LogError("Role assignment failed for provisioned user {UserId} in tenant {TenantId}.", newUser.Id, tenantId);
                await DeleteUserQuietlyAsync(userManager, newUser, logger);
                return "Failed to assign roles.";
            }

            var addedToSpace = await DefaultSpaceHelpers.EnsureDefaultSpaceMembershipAsync(
                accountsDbContext, tenantId, centralSpaceId.Value, newUser.Id, actingUserId, logger);
            if (!addedToSpace)
            {
                await DeleteUserQuietlyAsync(userManager, newUser, logger);
                return "Failed to add the user to the Central space.";
            }
        }
        catch (Exception ex)
        {
            logger.LogError(ex, "Failed to provision user {UserId} in tenant {TenantId}.", newUser.Id, tenantId);
            await DeleteUserQuietlyAsync(userManager, newUser, logger);
            return "Failed to provision the user.";
        }

        return null;
    }

    private static async Task DeleteUserQuietlyAsync(
        UserManager<AccountUser> userManager,
        AccountUser user,
        ILogger logger)
    {
        try
        {
            var deleteResult = await userManager.DeleteAsync(user);
            if (!deleteResult.Succeeded)
            {
                logger.LogError("Failed to clean up provisioned user {UserId} after provisioning failure.", user.Id);
            }
        }
        catch (Exception ex)
        {
            logger.LogError(ex, "Failed to clean up provisioned user {UserId} after provisioning failure.", user.Id);
        }
    }
}
