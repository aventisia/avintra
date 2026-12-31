using System.Globalization;
using System.Text.Json;
using AspNetToolkit.Utils;

namespace WorkspaceAPIs.Features.CloudConnectors.M365.Outlook.Helpers;

/// <summary>
/// Turns the List Emails inputs into Microsoft Graph <c>$filter</c>, <c>$select</c> and <c>$orderby</c> options,
/// covering the same inputs as the Corsair Outlook list action.
/// </summary>
public static class OutlookMessageQueryHelpers
{
    private static readonly (string Key, string Property, string Clause)[] TextFilters =
    [
        ("subject", "subject", "subject eq '{0}'"),
        ("subjectContains", "subject", "contains(subject,'{0}')"),
        ("subjectStartsWith", "subject", "startsWith(subject,'{0}')"),
        ("subjectEndsWith", "subject", "endsWith(subject,'{0}')"),
        ("fromAddress", "from/emailAddress/address", "from/emailAddress/address eq '{0}'"),
        ("importance", "importance", "importance eq '{0}'"),
        ("conversationId", "conversationId", "conversationId eq '{0}'"),
    ];

    private static readonly (string Key, string Label, string Property, string Operator)[] DateFilters =
    [
        ("sentDateTimeGt", "Sent After", "sentDateTime", "gt"),
        ("sentDateTimeLt", "Sent Before", "sentDateTime", "lt"),
        ("receivedDateTimeGe", "Received On Or After", "receivedDateTime", "ge"),
        ("receivedDateTimeGt", "Received After", "receivedDateTime", "gt"),
        ("receivedDateTimeLe", "Received On Or Before", "receivedDateTime", "le"),
        ("receivedDateTimeLt", "Received Before", "receivedDateTime", "lt"),
    ];

    public static string AppendListOptions(string url, Dictionary<string, object> payload)
    {
        var orderBy = GetStrings(payload, "orderBy");
        var options = new (string Name, string Value)[]
        {
            ("$filter", BuildFilter(payload, orderBy)),
            ("$select", string.Join(",", GetStrings(payload, "select"))),
            ("$orderby", string.Join(",", orderBy)),
        };

        return options
            .Where(option => option.Value.Length > 0)
            .Aggregate(url, (current, option) =>
                CloudConnectionPayloadUtil.AppendQueryParameter(current, option.Name, option.Value));
    }

    private static string BuildFilter(Dictionary<string, object> payload, List<string> orderBy)
    {
        var filters = new List<(string Property, string Clause)>();

        // IMPORTANT NOTE: saved flows still send the older one-way switches, so an explicit Is Read or
        // Has Attachments replaces its switch instead of contradicting it.
        var isRead = GetOptionalBool(payload, "isRead")
            ?? (CloudConnectionPayloadUtil.GetBool(payload, "unreadOnly") ? false : null);
        var hasAttachments = GetOptionalBool(payload, "hasAttachments")
            ?? (CloudConnectionPayloadUtil.GetBool(payload, "onlyWithAttachments") ? true : null);

        if (isRead is not null)
            filters.Add(("isRead", $"isRead eq {(isRead.Value ? "true" : "false")}"));

        if (hasAttachments is not null)
            filters.Add(("hasAttachments", $"hasAttachments eq {(hasAttachments.Value ? "true" : "false")}"));

        foreach (var (key, property, clause) in TextFilters)
        {
            var value = CloudConnectionPayloadUtil.GetValue(payload, key);
            if (value.Length > 0)
                filters.Add((property, string.Format(clause, EscapeLiteral(value))));
        }

        foreach (var (key, label, property, comparison) in DateFilters)
        {
            var value = CloudConnectionPayloadUtil.GetValue(payload, key);
            if (value.Length > 0)
                filters.Add((property, $"{property} {comparison} {ToGraphDate(value, label)}"));
        }

        var categories = GetStrings(payload, "categories")
            .Select(category => $"categories/any(c:c eq '{EscapeLiteral(category)}')")
            .ToList();

        if (categories.Count > 0)
            filters.Add(("categories", $"({string.Join(" or ", categories)})"));

        return JoinInSortOrder(filters, orderBy);
    }

    // IMPORTANT NOTE: Graph answers InefficientFilter unless every $orderby property is also in $filter,
    // in the same order and ahead of the others, so a sorted date without a condition gets an open one.
    private static string JoinInSortOrder(List<(string Property, string Clause)> filters, List<string> orderBy)
    {
        if (filters.Count == 0)
            return string.Empty;

        var sorted = orderBy.Select(item => item.Split(' ')[0]).ToList();

        foreach (var property in sorted.Where(name => name is "receivedDateTime" or "sentDateTime"))
        {
            if (filters.All(filter => filter.Property != property))
                filters.Add((property, $"{property} ge 1900-01-01T00:00:00Z"));
        }

        return string.Join(" and ", filters
            .OrderBy(filter => sorted.IndexOf(filter.Property) is var index && index >= 0 ? index : int.MaxValue)
            .Select(filter => filter.Clause));
    }

    private static bool? GetOptionalBool(Dictionary<string, object> payload, string key) =>
        bool.TryParse(CloudConnectionPayloadUtil.GetValue(payload, key), out var value) ? value : null;

    private static List<string> GetStrings(Dictionary<string, object> payload, string key)
    {
        var value = CloudConnectionPayloadUtil.GetPayloadValue(payload, key);
        var items = value is JsonElement { ValueKind: JsonValueKind.Array } array
            ? array.EnumerateArray().Select(item => item.ToString())
            : (value?.ToString() ?? string.Empty).Split(',');

        return items.Select(item => item.Trim()).Where(item => item.Length > 0).ToList();
    }

    private static string EscapeLiteral(string value) => value.Replace("'", "''", StringComparison.Ordinal);

    private static string ToGraphDate(string value, string label) =>
        DateTimeOffset.TryParse(value, CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal, out var date)
            ? date.UtcDateTime.ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", CultureInfo.InvariantCulture)
            : throw new OutlookConnectorException($"'{value}' is not a valid date for {label}. Use a value like 2026-01-31T09:00:00Z.");
}
