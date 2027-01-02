using System.Security.Cryptography;

namespace WorkspaceAPIs.Helpers;

/// <summary>A model that passed the test requests and may build automations.</summary>
public sealed record AutomationBuildModel(string Provider, string Model, string Name);

/// <summary>Who may build an automation from chat, and with which model.</summary>
public static class AutomationBuildRules
{
    public const string CommunityRefusal = "Creating automations from chat needs a Commercial or Enterprise edition.";

    public const string DeveloperRefusal = "Only Tenant Developers can create automations.";

    // IMPORTANT NOTE: add a model only after it passes the 30 test requests of #1048.
    public static IReadOnlyList<AutomationBuildModel> Models { get; } =
    [
        new("anthropic", "claude-sonnet-5-5", "Claude Sonnet 5.5"),
        new("openai", "gpt-5.6-terra", "GPT-5.6 Terra"),
    ];

    public static string? Refusal(bool isCommunity, bool isDeveloper) =>
        isCommunity ? CommunityRefusal : isDeveloper ? null : DeveloperRefusal;

    public static bool AllowsModel(string provider, string model) => Models.Any(allowed =>
        string.Equals(allowed.Provider, provider, StringComparison.OrdinalIgnoreCase)
        && string.Equals(allowed.Model, model, StringComparison.OrdinalIgnoreCase));

    /// <summary>The same Blueprint in the same chat always has the same key; null when it is not a Blueprint.</summary>
    public static string? BuildKey(Guid conversationId, string blueprint)
    {
        try
        {
            if (JsonNode.Parse(blueprint) is not JsonObject plan || plan["steps"] is not JsonArray { Count: > 0 })
                return null;

            var bytes = System.Text.Encoding.UTF8.GetBytes($"{conversationId:N}\n{plan.ToJsonString()}");
            return Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
        }
        catch (System.Text.Json.JsonException)
        {
            return null;
        }
    }
}
