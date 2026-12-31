namespace AccountsAPIs.Helpers;

/// <summary>
/// Seeds the billing detail every tenant needs before it can update billing details or pay for a plan.
/// </summary>
public static class BillingDetailHelpers
{
    /// <summary>
    /// Creates an empty billing detail for the tenant tied to its subscription when none exists.
    /// </summary>
    /// <remarks>
    /// Uses raw SQL on purpose. The <c>AccountsDbContext.SaveChanges</c> override stamps every
    /// newly added <see cref="IMustHaveTenant"/> entity with the current request's tenant id, which
    /// would attach the billing detail to the Super Admin's tenant instead of the new tenant.
    /// </remarks>
    public static async Task<bool> EnsureDefaultBillingDetailAsync(
        AccountsDbContext accountsDbContext,
        Guid tenantId,
        Guid subscriptionId,
        CountriesEnum country,
        string? billingEmail,
        string? contactPerson,
        Guid createdByUserId,
        ILogger logger)
    {
        try
        {
            var billingDetailId = Guid.NewGuid();
            var now = DateTimeOffset.UtcNow;
            var countryName = country.ToString();
            var email = billingEmail ?? string.Empty;
            var contact = contactPerson ?? string.Empty;

            // IMPORTANT NOTE: single statement for check-and-insert; SaveChanges cannot be used here
            // (no request context, see remarks above).
            await accountsDbContext.Database.ExecuteSqlInterpolatedAsync(
                $@"INSERT INTO ""BillingDetails"" (""Id"", ""TenantId"", ""AddressLine1"", ""AddressLine2"", ""City"", ""PostalCode"", ""State"", ""Country"", ""IsWillingToFileGst"", ""GstNumber"", ""SubscriptionId"", ""CreatedByUserId"", ""CreatedOn"", ""LastModifiedByUserId"", ""LastModifiedOn"", ""IsDisabled"", ""BillingEmail"", ""ContactPerson"")
                   SELECT {billingDetailId}, {tenantId}, {string.Empty}, NULL, {string.Empty}, {string.Empty}, {string.Empty}, {countryName}, {false}, NULL, {subscriptionId}, {createdByUserId}, {now}, {createdByUserId}, {now}, {false}, {email}, {contact}
                   WHERE NOT EXISTS (SELECT 1 FROM ""BillingDetails"" WHERE ""TenantId"" = {tenantId})");

            return true;
        }
        catch (Exception ex)
        {
            logger.LogError(ex, "Failed to seed the default billing detail for tenant {TenantId}.", tenantId);
            return false;
        }
    }
}
