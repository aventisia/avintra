namespace AccountsAPIs.Helpers;

/// <summary>
/// Prices credit top-ups.
/// </summary>
public static class TopUpHelpers
{
    private const int CreditsPerPack = 500;
    private const decimal IndiaTaxMultiplier = 1.18m;

    // IMPORTANT NOTE: the web app shows these prices from credit-price-map.ee.ts; change both together.
    private static readonly Dictionary<CurrencyTypesEnum, decimal> PricePerPack = new()
    {
        { CurrencyTypesEnum.USD, 1m },
        { CurrencyTypesEnum.INR, 90m },
        { CurrencyTypesEnum.EUR, 0.9m },
        { CurrencyTypesEnum.GBP, 0.8m },
    };

    /// <summary>
    /// Calculates the amount to charge for a top-up, or returns false when the credits or currency cannot be sold.
    /// </summary>
    public static bool TryCalculateAmount(int credits, CurrencyTypesEnum currency, bool appliesIndiaTax, out decimal amount)
    {
        amount = 0;
        if (credits < CreditsPerPack || credits % CreditsPerPack != 0 || !PricePerPack.TryGetValue(currency, out var pricePerPack))
            return false;

        amount = credits / CreditsPerPack * pricePerPack;
        if (appliesIndiaTax)
            amount = Math.Round(amount * IndiaTaxMultiplier, 2);

        return true;
    }
}
