using System.Globalization;
using NodeLibrary.Enums;

namespace WorkspaceAPIs.Helpers;

/// <summary>Checks the values chat writes: their kind, the values they use and anything secret.</summary>
public static partial class AutomationValueChecks
{
    private static readonly string[] SecretNameEndings =
    [
        "password", "passwd", "pwd", "passcode", "secret", "secrets", "secretkey", "secretvalues",
        "apikey", "privatekey", "accesskey", "accountkey", "signingkey", "sshkey", "licensekey", "deploykey",
        "apifykey", "openaikey", "integrationkey",
    ];

    private static readonly string[] SensitiveNameEndings =
        ["authorization", "authorizationheader", "authheadervalue", "webhookauth", "cookie", "cookies", "credentials"];

    private static readonly string[] CursorMarkers =
        ["page", "paging", "paginat", "next", "continu", "sync", "scroll", "skip", "offset", "cursor", "previous"];

    /// <summary>True for a password, token or key: chat never fills it, and a person is asked to.</summary>
    public static bool IsSecretName(string name)
    {
        var plain = Plain(name);
        return SecretNameEndings.Any(plain.EndsWith)
            || (plain.EndsWith("token") && !CursorMarkers.Any(plain.Contains));
    }

    /// <summary>True for a value only a person should set, such as cookies or a whole credential.</summary>
    public static bool IsSensitiveName(string name) => SensitiveNameEndings.Any(Plain(name).EndsWith);

    private static string Plain(string name) => name.Replace("_", "").Replace("-", "").ToLowerInvariant();

    /// <summary>True when the value holds a password or key, whether by its shape or by the name given to it.</summary>
    public static bool LooksSecret(JsonNode? value) => value switch
    {
        JsonObject o => IsSecretRow(o)
            || o.Any(property => HoldsSecret(property.Key, property.Value) || LooksSecret(property.Value)),
        JsonArray a => a.Any(LooksSecret),
        JsonValue v when v.TryGetValue<string>(out var text) =>
            SecretPattern().IsMatch(text) || LooksSecret(ParseContainer(text)),
        _ => false,
    };

    /// <summary>True when a value with this name is typed text, not a reference, and the name marks it secret.</summary>
    public static bool HoldsSecret(string name, JsonNode? value) =>
        (IsSecretName(name) || IsSensitiveName(name))
        && value is JsonValue v
        && v.TryGetValue<string>(out var text)
        && SchemeWord().Replace(PlainReference().Replace(text, ""), "").Trim().Length > 0;

    private static bool IsSecretRow(JsonObject row) =>
        (row["name"] ?? row["key"]) is JsonValue name
        && name.TryGetValue<string>(out var text)
        && HoldsSecret(text, row["value"]);

    public static IEnumerable<string> Strings(JsonNode? value) => value switch
    {
        JsonObject o => o.SelectMany(property => Strings(property.Value)),
        JsonArray a => a.SelectMany(Strings),
        JsonValue v when v.TryGetValue<string>(out var text) => [text],
        _ => [],
    };

    /// <summary>
    /// Returns the value names a chat-written setting uses. False means it holds something other than
    /// typed text and plain references.
    /// </summary>
    public static bool TryReadReferences(JsonNode? value, out List<string> names)
    {
        var found = new List<string>();

        // IMPORTANT NOTE: the run engine resolves in passes, so braces on both sides of a reference that
        // resolves to nothing join into a new placeholder. Nothing left over may form one.
        // IMPORTANT NOTE: the engine also resolves property names, and reads U+E000 and U+E001 back as braces.
        var plain = Strings(value).Concat(PropertyNames(value)).All(text =>
            text.AsSpan().IndexOfAny('\uE000', '\uE001') < 0
            && !PlainReference().Replace(text, match =>
            {
                found.Add(match.Groups["name"].Value);
                return "";
            }).Contains("{{", StringComparison.Ordinal));

        names = found;
        return plain;
    }

    private static IEnumerable<string> PropertyNames(JsonNode? value) => value switch
    {
        JsonObject o => o.SelectMany(property => PropertyNames(property.Value).Prepend(property.Key)),
        JsonArray a => a.SelectMany(PropertyNames),
        _ => [],
    };

    /// <summary>Every name an existing setting might use, including inside expressions.</summary>
    public static IEnumerable<string> MentionedNames(JsonNode? value) =>
        Strings(value)
            .SelectMany(text => Placeholder().Matches(text))
            .SelectMany(placeholder => Identifier().Matches(placeholder.Groups[1].Value))
            .Select(match => match.Value);

    public static bool IsIdentifier(string? text) => text != null && WholeIdentifier().IsMatch(text);

    public static bool IsReference(string text) => WholeReference().IsMatch(text);

    /// <summary>Converts a value from the plan to the form the canvas stores, or says what is wrong.</summary>
    public static JsonNode? Normalize(AutomationSetting setting, JsonNode? value, out string? problem)
    {
        problem = null;
        var text = value is JsonValue v && v.TryGetValue<string>(out var s) ? s : null;

        switch (setting.Kind)
        {
            case AutomationSettingKind.Text or AutomationSettingKind.Code or AutomationSettingKind.Credential:
                if (text == null)
                    problem = "must be text";
                break;

            case AutomationSettingKind.Number:
                if (value?.GetValueKind() != JsonValueKind.Number
                    && !(text != null && (IsReference(text) || (double.TryParse(text,
                        NumberStyles.Float, CultureInfo.InvariantCulture, out var number) && double.IsFinite(number)))))
                    problem = "must be a number";
                break;

            case AutomationSettingKind.Switch:
                if (value?.GetValueKind() is not (JsonValueKind.True or JsonValueKind.False))
                    problem = "must be true or false";
                break;

            case AutomationSettingKind.Choice:
                if (text == null || (setting.Options != null && !setting.Options.Contains(text)))
                    problem = $"must be one of: {string.Join(", ", setting.Options ?? [])}";
                break;

            case AutomationSettingKind.Tags:
                if (!(text != null && IsReference(text))
                    && !(value is JsonArray tags && tags.All(tag => tag?.GetValueKind() == JsonValueKind.String)))
                    problem = "must be a list of text";
                break;

            case AutomationSettingKind.Json:
                if (value is not (JsonObject or JsonArray) && !(text != null && (IsReference(text) || IsJson(text))))
                    problem = "must be a JSON object or list";
                break;

            case AutomationSettingKind.VariableList:
                if (text == null || !(IsIdentifier(text) || IsReference(text)))
                    problem = "must name one list, such as {{Step_Result}}";
                break;

            case AutomationSettingKind.NameValues:
                if (value is not JsonArray rows || rows.Any(row =>
                        row is not JsonObject o
                        || o["name"]?.GetValueKind() != JsonValueKind.String
                        || o["value"]?.GetValueKind() != JsonValueKind.String
                        || o.Count != 2))
                    problem = "must be a list of {\"name\": text, \"value\": text}";
                break;

            case AutomationSettingKind.Conditions:
                return NormalizeConditions(value, out problem);

            case AutomationSettingKind.Secret:
                problem = "is a password or token, which chat never fills; a person sets it in Studio";
                break;

            default:
                problem = "can only be set in Studio";
                break;
        }

        return problem == null ? value?.DeepClone() : null;
    }

    private static JsonArray? NormalizeConditions(JsonNode? value, out string? problem)
    {
        problem = "must be a list of groups of {\"FirstValue\", \"ComparisonOperator\", \"SecondValue\"}; "
            + $"operators: {string.Join(", ", Enum.GetNames<ComparisonOperatorEnum>())}";

        if (value is not JsonArray groups || groups.Count == 0)
            return null;

        var result = new JsonArray();
        for (var g = 0; g < groups.Count; g++)
        {
            if (groups[g] is not JsonArray conditions || conditions.Count == 0)
                return null;

            var group = new JsonArray();
            for (var c = 0; c < conditions.Count; c++)
            {
                if (conditions[c] is not JsonObject condition
                    || condition["FirstValue"]?.GetValueKind() != JsonValueKind.String
                    || !Enum.GetNames<ComparisonOperatorEnum>().Contains(condition["ComparisonOperator"]?.ToString())
                    || (condition["SecondValue"] is { } second && second.GetValueKind() != JsonValueKind.String))
                    return null;

                group.Add(new JsonObject
                {
                    ["FirstValue"] = condition["FirstValue"]!.DeepClone(),
                    ["ComparisonOperator"] = condition["ComparisonOperator"]!.DeepClone(),
                    ["SecondValue"] = condition["SecondValue"]?.DeepClone() ?? "",
                    ["Id"] = $"group-{g + 1}-condition-{c + 1}",
                });
            }

            result.Add(group);
        }

        problem = null;
        return result;
    }

    public static bool IsJson(string text) => ParseContainer(text) != null;

    private static JsonNode? ParseContainer(string text)
    {
        if (text.TrimStart() is not ['{' or '[', ..])
            return null;

        try
        {
            return JsonNode.Parse(text) is var node and (JsonObject or JsonArray) ? node : null;
        }
        catch (System.Text.Json.JsonException)
        {
            return null;
        }
    }

    [GeneratedRegex(@"\{\{\s*(?<name>[A-Za-z_]\w*)(?:\.[A-Za-z_]\w*|\[\d+\])*\s*\}\}")]
    private static partial Regex PlainReference();

    [GeneratedRegex(@"^\s*\{\{\s*[A-Za-z_]\w*(?:\.[A-Za-z_]\w*|\[\d+\])*\s*\}\}\s*$")]
    private static partial Regex WholeReference();

    [GeneratedRegex(@"\{\{([^{}]+)\}\}")]
    private static partial Regex Placeholder();

    [GeneratedRegex(@"(?<![\w.])[A-Za-z_]\w*")]
    private static partial Regex Identifier();

    [GeneratedRegex(@"^[A-Za-z_]\w*$")]
    private static partial Regex WholeIdentifier();

    [GeneratedRegex(@"^\s*(?:bearer|basic|token)\b", RegexOptions.IgnoreCase)]
    private static partial Regex SchemeWord();

    [GeneratedRegex(
        """
        -----BEGIN[A-Z\ ]*PRIVATE\ KEY-----
        | \bsk-[A-Za-z0-9_\-]{16,}
        | \b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}
        | \bxox[abposr]-[A-Za-z0-9\-]{10,}
        | \bAKIA[0-9A-Z]{16}\b
        | \bAIza[0-9A-Za-z_\-]{30,}
        | \beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}
        | \bSG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}
        | \b[a-z][a-z0-9+.\-]*://[^/\s:@{}"']+:[^/\s@{}"']{3,}@
        | \bbearer\s+(?=[A-Za-z._~+/=\-]*\d)[A-Za-z0-9._~+/=\-]{20,}
        | (?:password|passwd|pwd|secret|api[_\-]?key|access[_\-]?key|access[_\-]?token|client[_\-]?secret)
          ["']?\s*[:=]\s*
          (?: ["'][^"'{}\s]{4,}["'] | (?=[^\s"'{}&;,()\[\]]*[\d!@$%^*])[^\s"'{}&;,()\[\]]{6,} )
        | [?&](?:access_token|auth_token|api_?key|api-key|token|secret|password|pwd|sig)=(?=[^&\s{}"']*\d)[^&\s{}"']{8,}
        | (?:authorization|x-api-key|api-key|x-auth-token)["']?\s*[:=]\s*["']?(?:(?:bearer|basic|token)\s+)?
          (?=[A-Za-z._~+/=\-]*\d)[A-Za-z0-9._~+/=\-]{12,}
        """,
        RegexOptions.IgnoreCase | RegexOptions.IgnorePatternWhitespace,
        matchTimeoutMilliseconds: 1000)]
    private static partial Regex SecretPattern();
}
