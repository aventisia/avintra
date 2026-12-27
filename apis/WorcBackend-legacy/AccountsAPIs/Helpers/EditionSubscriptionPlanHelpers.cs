namespace AccountsAPIs.Helpers;

/// <summary>
/// Subscription plans each deployment edition seeds, and the ones its host tenant and new signups subscribe to.
/// </summary>
public static class EditionSubscriptionPlanHelpers
{
    /// <summary>
    /// Prefix of the unique name a retired pre-#467 Default plan keeps, so it never matches a seeded plan.
    /// </summary>
    public const string RetiredDefaultUniqueNamePrefix = "default-";

    private const int CommunityEditionOrder = 0;
    private const int EnterpriseEditionOrder = 1;
    private const int CommercialEditionOrder = 2;
    private const string LegacyCommunityDefaultUniqueName = "default-none-yearly-usd";

    /// <summary>
    /// Builds the <c>type-frequency-currency</c> unique name shared by every plan of that combination.
    /// </summary>
    public static string BuildUniqueName(SubscriptionPlanTypeEnum type, SubscriptionFrequenciesEnum frequency, CurrencyTypesEnum currency)
    {
        return $"{type}-{frequency}-{currency}".ToLowerInvariant();
    }

    /// <summary>
    /// All plans the running edition seeds, host plan included.
    /// </summary>
    public static List<SubscriptionPlan> GetSeedPlans(EnvironmentConfig environmentConfig, Guid userId)
    {
        return IsCommercialDeployment(environmentConfig)
            ? [
                StarterMonthlyPlan(userId),
                ProMonthlyPlan(CurrencyTypesEnum.INR, 5700, userId),
                ProMonthlyPlan(CurrencyTypesEnum.USD, 60, userId),
                ProYearlyInrPlan(userId),
                ProYearlyPlan(CurrencyTypesEnum.USD, 576, userId)
            ]
            : [GetHostPlan(environmentConfig, userId)];
    }

    /// <summary>
    /// Plan the deployment's host (super user) tenant subscribes to.
    /// </summary>
    public static SubscriptionPlan GetHostPlan(EnvironmentConfig environmentConfig, Guid userId)
    {
        if (environmentConfig.IsCommunityDeployment) return CommunityPlan(userId);

        return IsCommercialDeployment(environmentConfig) ? ProYearlyInrPlan(userId) : EnterprisePlan(userId);
    }

    /// <summary>
    /// Plan a newly signed-up tenant subscribes to.
    /// </summary>
    public static SubscriptionPlan GetSignupPlan(EnvironmentConfig environmentConfig, Guid userId)
    {
        return IsCommercialDeployment(environmentConfig) ? StarterMonthlyPlan(userId) : GetHostPlan(environmentConfig, userId);
    }

    /// <summary>
    /// Whether the running deployment is the paid multi-tenant Commercial edition.
    /// </summary>
    public static bool IsCommercialDeployment(EnvironmentConfig environmentConfig)
    {
        return !environmentConfig.IsCommunityDeployment &&
            environmentConfig.OnPremTenantType.Equals(OnPremTenantTypesEnum.Commercial.ToString(), StringComparison.InvariantCultureIgnoreCase);
    }

    /// <summary>
    /// Whether restarting under the running edition upgrades the host subscription from <paramref name="currentPlan"/>:
    /// the plan is a seeded default plan of a lower edition.
    /// </summary>
    public static bool IsUpgradeFromDefaultPlan(EnvironmentConfig environmentConfig, SubscriptionPlan currentPlan)
    {
        if (!currentPlan.IsDefault) return false;

        var planEditionOrder = GetDefaultPlanEditionOrder(currentPlan);
        return planEditionOrder.HasValue && planEditionOrder.Value < GetEditionOrder(environmentConfig);
    }

    private static int GetEditionOrder(EnvironmentConfig environmentConfig)
    {
        if (environmentConfig.IsCommunityDeployment) return CommunityEditionOrder;

        return IsCommercialDeployment(environmentConfig) ? CommercialEditionOrder : EnterpriseEditionOrder;
    }

    private static int? GetDefaultPlanEditionOrder(SubscriptionPlan plan)
    {
        if (plan.UniqueName == BuildUniqueName(SubscriptionPlanTypeEnum.None, SubscriptionFrequenciesEnum.Yearly, CurrencyTypesEnum.INR) ||
            plan.UniqueName == LegacyCommunityDefaultUniqueName ||
            (string.IsNullOrEmpty(plan.UniqueName) && plan.Type == SubscriptionPlanTypeEnum.None))
            return CommunityEditionOrder;
        if (plan.UniqueName == BuildUniqueName(SubscriptionPlanTypeEnum.Enterprise, SubscriptionFrequenciesEnum.Yearly, CurrencyTypesEnum.INR))
            return EnterpriseEditionOrder;
        if (plan.UniqueName == BuildUniqueName(SubscriptionPlanTypeEnum.Pro, SubscriptionFrequenciesEnum.Yearly, CurrencyTypesEnum.INR))
            return CommercialEditionOrder;

        return null;
    }

    private static SubscriptionPlan CommunityPlan(Guid userId) =>
        CreatePlan("Community", SubscriptionPlanTypeEnum.None, SubscriptionFrequenciesEnum.Yearly, CurrencyTypesEnum.INR, PlanStatusTypesEnum.Custom, 0, ulong.MaxValue, 0, 0, 1, 1, userId);

    private static SubscriptionPlan EnterprisePlan(Guid userId) =>
        CreatePlan("Enterprise", SubscriptionPlanTypeEnum.Enterprise, SubscriptionFrequenciesEnum.Yearly, CurrencyTypesEnum.INR, PlanStatusTypesEnum.Custom, 0, ulong.MaxValue, 0, 0, 0, 365, userId);

    private static SubscriptionPlan StarterMonthlyPlan(Guid userId) =>
        CreatePlan("Starter", SubscriptionPlanTypeEnum.Starter, SubscriptionFrequenciesEnum.Monthly, CurrencyTypesEnum.INR, PlanStatusTypesEnum.Current, 0, 500, 50, 3, 1, 1, userId);

    private static SubscriptionPlan ProMonthlyPlan(CurrencyTypesEnum currency, decimal price, Guid userId) =>
        CreatePlan("Pro", SubscriptionPlanTypeEnum.Pro, SubscriptionFrequenciesEnum.Monthly, currency, PlanStatusTypesEnum.Current, price, 30000, 200, 0, 0, 30, userId);

    private static SubscriptionPlan ProYearlyInrPlan(Guid userId) =>
        ProYearlyPlan(CurrencyTypesEnum.INR, 54720, userId);

    private static SubscriptionPlan ProYearlyPlan(CurrencyTypesEnum currency, decimal price, Guid userId) =>
        CreatePlan("Pro", SubscriptionPlanTypeEnum.Pro, SubscriptionFrequenciesEnum.Yearly, currency, PlanStatusTypesEnum.Current, price, 360000, 200, 0, 0, 30, userId);

    private static SubscriptionPlan CreatePlan(string name, SubscriptionPlanTypeEnum type, SubscriptionFrequenciesEnum frequency, CurrencyTypesEnum currency, PlanStatusTypesEnum status, decimal price, ulong maxCredits, int storageLimitMB, int maxUsers, int maxSpaces, int historyRetentionDays, Guid userId)
    {
        return new SubscriptionPlan
        {
            Name = name,
            Type = type,
            Frequency = frequency,
            Currency = currency,
            UniqueName = BuildUniqueName(type, frequency, currency),
            Price = price,
            MaxCredits = maxCredits,
            MaxPublishedItems = 0,
            MaxSpaces = maxSpaces,
            StorageLimitMB = storageLimitMB,
            MaxUsers = maxUsers,
            HistoryRetentionDays = historyRetentionDays,
            Status = status,
            IsDefault = true,
            IncludeTax = false,
            CreatedByUserId = userId,
            LastModifiedByUserId = userId
        };
    }
}
