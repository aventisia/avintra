using System.Globalization;

namespace AccountsAPIs.Helpers;

/// <summary>
/// Shared rules, user provisioning, session cleanup, and tenant lifecycle helpers for tenant management.
/// </summary>
public static class TenantsTableHelpers
{
    /// <summary>
    /// Number of days an archived tenant remains accessible before permanent deletion.
    /// </summary>
    public const int DeletionGracePeriodDays = 30;

    /// <summary>
    /// Maximum length of a tenant name.
    /// </summary>
    public const int TenantNameMaxLength = 100;

    private const string DeletedSuffix = "_deleted";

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
    /// Returns whether an archived tenant is still inside its 30-day sign-in restore window.
    /// </summary>
    public static bool IsArchivedWithinGracePeriod(Tenant? tenant, DateTimeOffset now)
    {
        return tenant?.ArchiveStatus == TenantArchiveStatusEnum.Archived
            && tenant.ArchivedOn.HasValue
            && now < GetDeletionDateTime(tenant.ArchivedOn.Value);
    }

    /// <summary>
    /// Returns whether users of the tenant may still sign in or refresh sessions at the given time.
    /// </summary>
    public static bool IsTenantAccessible(Tenant? tenant, DateTimeOffset now)
    {
        if (tenant == null)
            return false;

        return tenant.ArchiveStatus == TenantArchiveStatusEnum.Active
            || IsArchivedWithinGracePeriod(tenant, now);
    }

    /// <summary>
    /// Returns when an archived tenant is scheduled for permanent deletion.
    /// </summary>
    public static DateTimeOffset GetDeletionDateTime(DateTimeOffset archivedOn)
    {
        return archivedOn.AddDays(DeletionGracePeriodDays);
    }

    /// <summary>
    /// Returns whether the archived tenant is due for permanent deletion.
    /// </summary>
    public static bool IsDueForDeletion(Tenant tenant, DateTimeOffset now)
    {
        return tenant.ArchiveStatus == TenantArchiveStatusEnum.Archived
            && tenant.ArchivedOn.HasValue
            && GetDeletionDateTime(tenant.ArchivedOn.Value) <= now;
    }

    /// <summary>
    /// Returns the tenant users holding the Tenant Admin role who are active and not disabled.
    /// </summary>
    /// <param name="unitOfWork">The accounts unit of work.</param>
    /// <param name="tenantId">The tenant whose Tenant Admins are resolved.</param>
    public static async Task<List<TenantAdminRecipient>> GetActiveTenantAdminRecipientsAsync(IUnitOfWork unitOfWork, Guid tenantId)
    {
        var taRoleId = await unitOfWork.AccountRoleRepo
            .GetByConditionAsync(r => r.Name == CustomRolesEnum.TA.ToString())
            .Select(r => (Guid?)r.Id)
            .FirstOrDefaultAsync();

        if (!taRoleId.HasValue)
            return [];

        var candidates = await unitOfWork.AccountUserRepo
            .GetByConditionAsync(u =>
                u.TenantId == tenantId &&
                !u.IsDisabled &&
                u.UserRoles.Any(ur => ur.RoleId == taRoleId.Value))
            .Select(u => new { u.Id, u.Email, u.UserName, u.FirstName, u.DeactivatedOn })
            .ToListAsync();

        return candidates
            .Where(u => !IsDeactivated(u.DeactivatedOn))
            .Where(u => !string.IsNullOrWhiteSpace(u.Email ?? u.UserName))
            .Select(u => new TenantAdminRecipient(u.Id, (u.Email ?? u.UserName)!, u.FirstName))
            .ToList();
    }

    /// <summary>
    /// Emails every active Tenant Admin of the archived tenant the 30-day permanent-deletion notice.
    /// </summary>
    public static async Task SendArchiveDeletionNoticeAsync(
        IUnitOfWork unitOfWork,
        IEmailService emailService,
        EnvironmentConfig environmentConfig,
        ILogger logger,
        Guid tenantId,
        string tenantName,
        DateTimeOffset archivedOn)
    {
        var recipients = await GetActiveTenantAdminRecipientsAsync(unitOfWork, tenantId);
        if (recipients.Count == 0)
        {
            logger.LogWarning(
                "Archive deletion notice skipped for tenant {TenantId}: no active Tenant Admin recipient.",
                tenantId);
            return;
        }

        var deletionDate = GetDeletionDateTime(archivedOn);
        var deletionDateText = deletionDate.UtcDateTime.ToString("MMM dd, yyyy 'at' HH:mm 'UTC'", CultureInfo.InvariantCulture);
        var signInUrl = BuildSignInUrl(environmentConfig.AppBaseUrl);

        foreach (var recipient in recipients)
        {
            var placeholders = new Dictionary<string, string>
            {
                { "{{userFirstName}}", GetGreetingNameUtil.GetGreetingName(recipient.FirstName, recipient.Email) },
                { "{{tenantName}}", tenantName },
                { "{{deletionDate}}", deletionDateText },
                { "{{signInUrl}}", signInUrl }
            };

            var sent = await emailService.SendEmailUsingTemplate(
                EmailTypesEnum.TenantArchiveDeletionNotice,
                recipient.Email,
                placeholders);

            if (!sent)
            {
                logger.LogError(
                    "Failed to send archive deletion notice to UserId {UserId} for tenant {TenantId}.",
                    recipient.UserId,
                    tenantId);
            }
        }
    }

    /// <summary>
    /// Builds the URL users visit to sign in and restore an archived tenant.
    /// </summary>
    public static string BuildSignInUrl(string appBaseUrl)
    {
        var baseUrl = appBaseUrl?.Trim().TrimEnd('/');
        if (string.IsNullOrWhiteSpace(baseUrl))
            return "/accounts/login";

        if (!baseUrl.StartsWith("http", StringComparison.OrdinalIgnoreCase))
            baseUrl = "https://" + baseUrl;

        return $"{baseUrl}/accounts/login";
    }

    /// <summary>
    /// Builds a unique tenant name ending in <c>_deleted</c> within the 100-character limit.
    /// </summary>
    public static async Task<string> BuildDeletedTenantNameAsync(IUnitOfWork unitOfWork, Tenant tenant)
    {
        var currentName = tenant.Name.Trim();
        if (currentName.EndsWith(DeletedSuffix, StringComparison.OrdinalIgnoreCase))
            return currentName;

        var attempt = 1;
        while (true)
        {
            var suffix = attempt == 1 ? DeletedSuffix : $"_{attempt}{DeletedSuffix}";
            var baseName = TrimBaseName(currentName, TenantNameMaxLength - suffix.Length);
            var candidate = baseName + suffix;

            var nameTaken = await unitOfWork.TenantRepo
                .GetByConditionAsync(t => t.Id != tenant.Id && t.Name.ToLower() == candidate.ToLower())
                .AnyAsync();

            if (!nameTaken)
                return candidate;

            attempt++;
        }
    }

    private static string TrimBaseName(string name, int maxLength)
    {
        if (name.Length <= maxLength)
            return name;

        return name[..maxLength].TrimEnd();
    }

    private static bool IsDeactivated(DateTime deactivatedOn)
    {
        return deactivatedOn.ToUniversalTime() < DateTime.MaxValue.ToUniversalTime()
            && deactivatedOn.ToUniversalTime() != DateTime.MinValue.ToUniversalTime()
            && deactivatedOn.ToUniversalTime() != DateTime.MaxValue.ToUniversalTime();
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
    /// A Tenant Admin who receives the archive deletion notice.
    /// </summary>
    public sealed record TenantAdminRecipient(Guid UserId, string Email, string FirstName);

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
