using WorkspaceAPIs.Features.VoiceTelephony.DTOs;

namespace WorkspaceAPIs.Features.VoiceTelephony;

/// <summary>One resolved escalation destination.</summary>
public sealed class VoiceEscalationDestinationConfig
{
    /// <summary>The destination type: phone or sip.</summary>
    public string Type { get; init; } = string.Empty;

    /// <summary>The E.164 phone number for a phone destination.</summary>
    public string? Number { get; init; }

    /// <summary>The SIP target kind: queue, did, extension, or uri.</summary>
    public string? SipTargetType { get; init; }

    /// <summary>The SIP queue id, extension, DID, or full URI.</summary>
    public string? SipTargetValue { get; init; }

    /// <summary>The rule-level SIP domain, or null to use the agent default.</summary>
    public string? SipDomain { get; init; }

    /// <summary>The optional DTMF sequence sent after the SIP call is answered.</summary>
    public string? Dtmf { get; init; }
}

/// <summary>One escalation rule in priority order.</summary>
public sealed class VoiceEscalationRuleConfig
{
    /// <summary>The stable rule identifier.</summary>
    public string Id { get; init; } = string.Empty;

    /// <summary>The rule label shown to builders and test mode.</summary>
    public string Label { get; init; } = string.Empty;

    /// <summary>The natural-language condition the model matches.</summary>
    public string Condition { get; init; } = string.Empty;

    /// <summary>The primary destination.</summary>
    public VoiceEscalationDestinationConfig Destination { get; init; } = new();

    /// <summary>The optional fallback destination, one level deep.</summary>
    public VoiceEscalationDestinationConfig? FallbackDestination { get; init; }
}

/// <summary>Effective escalation settings for one VoiceAgent version.</summary>
public sealed class VoiceEscalationConfig
{
    /// <summary>The rule cap accepted in one configuration.</summary>
    public const int MaxRules = 10;

    /// <summary>The condition cap accepted in one rule.</summary>
    public const int MaxConditionLength = 300;

    /// <summary>The label cap accepted in one rule.</summary>
    public const int MaxLabelLength = 60;

    /// <summary>The fallback message cap.</summary>
    public const int MaxFallbackMessageLength = 500;

    /// <summary>The support email cap.</summary>
    public const int MaxLastFallbackEmailLength = 254;

    /// <summary>Whether escalation is enabled.</summary>
    public bool Enabled { get; init; }

    /// <summary>The rules in priority order.</summary>
    public IReadOnlyList<VoiceEscalationRuleConfig> Rules { get; init; } = [];

    /// <summary>The spoken fallback: reprompt, message, or end.</summary>
    public string Fallback { get; init; } = "reprompt";

    /// <summary>The closing message used when fallback is message.</summary>
    public string? FallbackMessage { get; init; }

    /// <summary>Whether all failed destinations fall back to creating a support case.</summary>
    public bool LastFallbackEnabled { get; init; }

    /// <summary>The support email used by the last fallback.</summary>
    public string? LastFallbackEmail { get; init; }
}

/// <summary>
/// Composes and validates SIP destinations shared by voice settings resolution and publish validation.
/// </summary>
public static class SipDestinationHelper
{
    /// <summary>SIP target kinds accepted in a voice escalation rule.</summary>
    public static IReadOnlySet<string> AllowedTargetTypes => AllowedTargetTypeSet;

    /// <summary>Longest accepted DTMF sequence.</summary>
    public const int MaxDtmfLength = 32;

    private static readonly HashSet<string> AllowedTargetTypeSet = new(StringComparer.OrdinalIgnoreCase)
    {
        "queue",
        "did",
        "extension",
        "uri"
    };

    private static readonly Regex E164Pattern =
        new(@"^\+[1-9]\d{6,14}$", RegexOptions.Compiled | RegexOptions.CultureInvariant);

    private static readonly Regex DomainPattern =
        new(@"^(?=.{1,200}$)([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$",
            RegexOptions.Compiled | RegexOptions.CultureInvariant);

    private static readonly Regex DtmfPattern =
        new(@"^[0-9*#w]+$", RegexOptions.Compiled | RegexOptions.CultureInvariant);

    private static readonly Regex ExtensionPattern =
        new(@"^[A-Za-z0-9_.\-]{1,32}$", RegexOptions.Compiled | RegexOptions.CultureInvariant);

    private static readonly Regex DidPattern =
        new(@"^\+?\d{3,15}$", RegexOptions.Compiled | RegexOptions.CultureInvariant);

    /// <summary>
    /// Reports whether a value is a valid E.164 phone number.
    /// </summary>
    public static bool IsE164(string? value) =>
        !string.IsNullOrWhiteSpace(value) && E164Pattern.IsMatch(value.Trim());

    /// <summary>
    /// Reports whether a value sits in a premium-rate range that the platform must never dial.
    /// </summary>
    public static bool IsPremiumRateNumber(string? value)
    {
        var number = value?.Trim() ?? string.Empty;
        return number.StartsWith("+1900", StringComparison.Ordinal) ||
            number.StartsWith("+1976", StringComparison.Ordinal);
    }

    /// <summary>
    /// Reports whether a value is a valid tenant SIP domain.
    /// </summary>
    public static bool IsValidDomain(string? value) =>
        !string.IsNullOrWhiteSpace(value) && DomainPattern.IsMatch(value.Trim());

    /// <summary>
    /// Reports whether a value is a non-empty DTMF sequence of digits, `*`, `#`, and `w` pauses.
    /// </summary>
    public static bool IsValidDtmf(string? value) =>
        !string.IsNullOrEmpty(value) &&
        value.Length <= MaxDtmfLength &&
        DtmfPattern.IsMatch(value);

    /// <summary>
    /// Validates one SIP destination and returns a user-facing error, or null when valid.
    /// A blank domain is allowed when <paramref name="requireDomain"/> is false because the
    /// agent's SIP domain supplies the default at dial time.
    /// </summary>
    public static string? Validate(
        string? targetType,
        string? targetValue,
        string? domain,
        bool requireDomain = true)
    {
        var type = targetType?.Trim().ToLowerInvariant() ?? string.Empty;
        if (!AllowedTargetTypeSet.Contains(type))
            return $"SIP destination type '{DisplayType(type)}' is not supported. Supported types: "
                + string.Join(", ", AllowedTargetTypeSet.OrderBy(name => name, StringComparer.Ordinal)) + ".";

        var value = targetValue?.Trim() ?? string.Empty;
        if (string.IsNullOrEmpty(value))
            return "SIP destination target value is required.";

        if (type == "uri")
            return IsSipUri(value) ? null : "SIP destination target must be a full sip: or sips: URI.";

        var trimmedDomain = domain?.Trim() ?? string.Empty;
        if (string.IsNullOrEmpty(trimmedDomain))
        {
            if (requireDomain)
                return "SIP destination domain is required unless the target is a full sip: or sips: URI.";
        }
        else if (!IsValidDomain(trimmedDomain))
        {
            return $"SIP destination domain '{DisplayType(trimmedDomain)}' is not a valid hostname.";
        }

        if (type == "did" && !DidPattern.IsMatch(value))
            return "SIP destination DID must contain 3 to 15 digits.";

        if (type != "did" && !ExtensionPattern.IsMatch(value))
            return "SIP destination queue or extension must be 1 to 32 letters, digits, dots, dashes, or underscores.";

        return null;
    }

    /// <summary>
    /// Composes the SIP URI the runtime dials. A full sip or sips URI is used as-is; a DID,
    /// queue, or extension is combined with the rule domain or the tenant default.
    /// </summary>
    public static bool TryComposeCallTo(
        string? targetType,
        string? targetValue,
        string? domain,
        out string callTo,
        out string? error)
    {
        callTo = string.Empty;
        error = Validate(targetType, targetValue, domain);
        if (error is not null)
            return false;

        var type = targetType!.Trim().ToLowerInvariant();
        var value = targetValue!.Trim();
        if (type == "uri")
        {
            callTo = value;
            return true;
        }

        var user = type == "did" ? value.TrimStart('+') : value;
        callTo = $"sip:{user}@{domain!.Trim()}";
        return true;
    }

    private static bool IsSipUri(string value) =>
        Uri.TryCreate(value, UriKind.Absolute, out var uri) &&
        (uri.Scheme == "sip" || uri.Scheme == "sips");

    private static string DisplayType(string value) =>
        string.Concat(value.Where(character => !char.IsControl(character)));
}

/// <summary>
/// Validates the one-digit DTMF menu a phone number presents instead of a single agent.
/// </summary>
public static class TelephonyMenuHelper
{
    /// <summary>The largest number of menu options one number accepts.</summary>
    public const int MaxOptions = 9;

    /// <summary>The smallest number of menu options one number accepts.</summary>
    public const int MinOptions = 2;

    /// <summary>The largest welcome message one number accepts.</summary>
    public const int MaxWelcomeMessageLength = 500;

    /// <summary>
    /// Reports whether a value is one DTMF digit from 1 to 9.
    /// </summary>
    public static bool IsValidDigit(string? value) =>
        value is { Length: 1 } && value[0] is >= '1' and <= '9';

    /// <summary>
    /// Validates the routing payload and returns a user-facing error, or null when valid.
    /// </summary>
    public static string? ValidateRouting(
        Guid? flowId,
        IReadOnlyCollection<TelephonyMenuOptionDto>? menuOptions)
    {
        var options = menuOptions ?? [];
        var hasFlow = flowId is { } id && id != Guid.Empty;

        if (hasFlow)
            return options.Count == 0
                ? null
                : "Choose a published voice agent or a menu with 2 to 9 options.";

        if (options.Count < MinOptions || options.Count > MaxOptions)
            return "Choose a published voice agent or a menu with 2 to 9 options.";

        var digits = options.Select(option => option.Digits).ToList();
        if (digits.Distinct(StringComparer.Ordinal).Count() != digits.Count ||
            digits.Any(digit => !IsValidDigit(digit)))
            return "Menu digits must be unique and between 1 and 9.";

        return null;
    }
}

/// <summary>
/// The tenant Twilio telephony values a VoiceAgent's escalation rules dial through. The
/// Twilio secret stays in the vault; the tenant setting stores only the credential ID.
/// </summary>
public sealed class VoiceTelephonyConfig
{
    /// <summary>The tenant vault credential ID for the Twilio account.</summary>
    public Guid CredentialId { get; init; }

    /// <summary>The E.164 caller ID presented on phone escalation.</summary>
    public string CallerIdNumber { get; init; } = string.Empty;

    /// <summary>The default Twilio SIP domain for SIP escalation.</summary>
    public string SipDomain { get; init; } = string.Empty;

    /// <summary>The E.164 number presented as From on SIP escalation calls.</summary>
    public string SipFromNumber { get; init; } = string.Empty;

    /// <summary>
    /// Maps the tenant telephony setting to the values escalation dials with.
    /// </summary>
    public static VoiceTelephonyConfig FromTenant(TenantTelephonySetting setting) => new()
    {
        CredentialId = setting.TwilioCredentialId,
        CallerIdNumber = setting.CallerIdNumber?.Trim() ?? string.Empty,
        SipDomain = setting.SipDomain?.Trim() ?? string.Empty,
        SipFromNumber = setting.SipFromNumber?.Trim() ?? string.Empty,
    };
}

/// <summary>
/// Reads and validates the VoiceAgent escalation rules array, migrating the legacy
/// single-destination keys to one phone rule when the array is absent.
/// </summary>
public static class VoiceEscalationRules
{
    /// <summary>The rule identifier used for a synthesized legacy rule.</summary>
    public const string LegacyRuleId = "legacy";

    /// <summary>The condition used when a legacy rule carries none.</summary>
    public const string LegacyCondition = "The caller asks for a person.";

    private static readonly Regex LastFallbackEmailPattern =
        new(@"^[^\s@,;<>()\[\]]+@[^\s@,;<>()\[\]]+\.[^\s@,;<>()\[\]]+$",
            RegexOptions.Compiled | RegexOptions.CultureInvariant);

    /// <summary>
    /// Reads the effective escalation configuration from one Voice AI node configuration.
    /// </summary>
    public static VoiceEscalationConfig Read(JsonObject? nodeConfig)
    {
        var enabled = VoiceConfigJson.GetBool(nodeConfig, VoiceAgentGraphHelpers.EscalationEnabledKey) == true;
        var fallback = NormalizeFallback(
            VoiceConfigJson.GetString(nodeConfig, VoiceAgentGraphHelpers.EscalationFallbackKey));
        var fallbackMessage = VoiceConfigJson.GetString(
            nodeConfig,
            VoiceAgentGraphHelpers.EscalationFallbackMessageKey)?.Trim();
        var lastFallbackEnabled = enabled &&
            VoiceConfigJson.GetBool(
                nodeConfig,
                VoiceAgentGraphHelpers.EscalationLastFallbackEnabledKey) == true;
        var lastFallbackEmail = VoiceConfigJson.GetString(
            nodeConfig,
            VoiceAgentGraphHelpers.EscalationLastFallbackEmailKey)?.Trim();
        var rulesArray = GetArray(nodeConfig, VoiceAgentGraphHelpers.EscalationRulesKey);
        var rules = ReadRules(rulesArray);

        if (rules.Count == 0 && enabled)
        {
            var legacyDestination = VoiceConfigJson.GetString(
                nodeConfig,
                VoiceAgentGraphHelpers.EscalationDestinationKey)?.Trim();
            if (!string.IsNullOrEmpty(legacyDestination))
            {
                rules.Add(new VoiceEscalationRuleConfig
                {
                    Id = LegacyRuleId,
                    Label = "Escalation",
                    Condition = ReadLegacyCondition(nodeConfig),
                    Destination = new VoiceEscalationDestinationConfig
                    {
                        Type = "phone",
                        Number = legacyDestination,
                    },
                });
            }
        }

        return new VoiceEscalationConfig
        {
            Enabled = enabled,
            Rules = rules,
            Fallback = fallback,
            FallbackMessage = string.IsNullOrEmpty(fallbackMessage) ? null : fallbackMessage,
            LastFallbackEnabled = lastFallbackEnabled,
            LastFallbackEmail = string.IsNullOrEmpty(lastFallbackEmail) ? null : lastFallbackEmail,
        };
    }

    /// <summary>
    /// Validates the escalation configuration and returns a user-facing error, or null when valid.
    /// </summary>
    public static string? Validate(JsonObject? nodeConfig, string? tenantSipDomain = null)
    {
        if (VoiceConfigJson.GetBool(nodeConfig, VoiceAgentGraphHelpers.EscalationEnabledKey) != true)
            return null;

        var fallbackMessage = VoiceConfigJson.GetString(
            nodeConfig,
            VoiceAgentGraphHelpers.EscalationFallbackMessageKey);
        if (!string.IsNullOrEmpty(fallbackMessage) &&
            fallbackMessage.Trim().Length > VoiceEscalationConfig.MaxFallbackMessageLength)
            return $"Voice agent escalation fallback message cannot exceed {VoiceEscalationConfig.MaxFallbackMessageLength} characters.";

        var fallback = NormalizeFallback(
            VoiceConfigJson.GetString(nodeConfig, VoiceAgentGraphHelpers.EscalationFallbackKey));
        if (!VoiceAgentGraphHelpers.AllowedEscalationFallbacks.Contains(fallback))
            return $"Voice agent escalation fallback '{fallback}' is not supported. Supported fallbacks: "
                + string.Join(", ", VoiceAgentGraphHelpers.AllowedEscalationFallbacks.OrderBy(name => name, StringComparer.Ordinal)) + ".";

        if (ValidateLastFallback(nodeConfig) is string lastFallbackError)
            return lastFallbackError;

        var array = GetArray(nodeConfig, VoiceAgentGraphHelpers.EscalationRulesKey);
        if (array is not { Count: > 0 })
            return ValidateLegacy(nodeConfig);

        if (array.Count > VoiceEscalationConfig.MaxRules)
            return $"Voice agent escalation cannot define more than {VoiceEscalationConfig.MaxRules} rules.";

        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var requireDomain = string.IsNullOrWhiteSpace(tenantSipDomain);
        for (var index = 0; index < array.Count; index++)
        {
            if (array[index] is not JsonObject rule)
                return $"Voice agent escalation rule {index + 1} must be an object.";

            var id = VoiceConfigJson.GetString(rule, "id")?.Trim() ?? string.Empty;
            if (string.IsNullOrWhiteSpace(id))
                return "Every voice agent escalation rule needs an id.";

            if (!ids.Add(id))
                return $"Voice agent escalation rule id '{id}' is listed more than once.";

            var label = VoiceConfigJson.GetString(rule, "label")?.Trim() ?? string.Empty;
            if (label.Length > VoiceEscalationConfig.MaxLabelLength)
                return $"Voice agent escalation rule '{id}' label cannot exceed {VoiceEscalationConfig.MaxLabelLength} characters.";

            var condition = VoiceConfigJson.GetString(rule, "condition")?.Trim() ?? string.Empty;
            if (string.IsNullOrWhiteSpace(condition))
                return $"Voice agent escalation rule '{id}' needs a condition.";

            if (condition.Length > VoiceEscalationConfig.MaxConditionLength)
                return $"Voice agent escalation rule '{id}' condition cannot exceed {VoiceEscalationConfig.MaxConditionLength} characters.";

            if (condition.Any(char.IsControl))
                return $"Voice agent escalation rule '{id}' condition cannot contain control characters.";

            if (ReadDestination(rule) is not VoiceEscalationDestinationConfig destination)
                return $"Voice agent escalation rule '{id}' needs a destination type of phone or sip.";

            if (ValidateDestination(rule, destination, id, requireDomain) is string destinationError)
                return destinationError;

            if (rule.TryGetPropertyValue("fallbackDestination", out var fallbackNode))
            {
                if (fallbackNode is not JsonObject fallbackRule ||
                    ReadDestination(fallbackRule) is not VoiceEscalationDestinationConfig fallbackDestination)
                    return $"Voice agent escalation rule '{id}' fallback destination needs a type of phone or sip.";

                if (fallbackRule.ContainsKey("fallbackDestination"))
                    return $"Voice agent escalation rule '{id}' fallback destination cannot have its own fallback.";

                if (ValidateDestination(fallbackRule, fallbackDestination, id, requireDomain) is string fallbackError)
                    return fallbackError;
            }
        }

        return null;
    }

    private static string? ValidateLastFallback(JsonObject? nodeConfig)
    {
        if (VoiceConfigJson.GetBool(
                nodeConfig,
                VoiceAgentGraphHelpers.EscalationLastFallbackEnabledKey) != true)
            return null;

        var email = VoiceConfigJson.GetString(
            nodeConfig,
            VoiceAgentGraphHelpers.EscalationLastFallbackEmailKey)?.Trim() ?? string.Empty;
        if (string.IsNullOrEmpty(email))
            return "Voice agent last fallback email is required when Last Fallback is enabled.";
        if (email.Length > VoiceEscalationConfig.MaxLastFallbackEmailLength)
            return $"Voice agent last fallback email cannot exceed {VoiceEscalationConfig.MaxLastFallbackEmailLength} characters.";
        if (email.Any(char.IsControl) || !LastFallbackEmailPattern.IsMatch(email))
            return "Voice agent last fallback email must be a valid email address.";
        return null;
    }

    private static string? ValidateLegacy(JsonObject? nodeConfig)
    {
        var destination = VoiceConfigJson.GetString(nodeConfig, VoiceAgentGraphHelpers.EscalationDestinationKey);
        if (!string.IsNullOrWhiteSpace(destination))
        {
            if (destination.Trim().Length > 200)
                return "Voice agent escalation destination cannot exceed 200 characters.";

            if (!SipDestinationHelper.IsE164(destination))
                return "Voice agent escalation destination must be an E.164 phone number.";
        }

        var fallback = VoiceConfigJson.GetString(nodeConfig, VoiceAgentGraphHelpers.EscalationFallbackKey);
        var normalizedFallback = NormalizeFallback(fallback);
        if (!VoiceAgentGraphHelpers.AllowedEscalationFallbacks.Contains(normalizedFallback))
            return $"Voice agent escalation fallback '{fallback}' is not supported. Supported fallbacks: "
                + string.Join(", ", VoiceAgentGraphHelpers.AllowedEscalationFallbacks.OrderBy(name => name, StringComparer.Ordinal)) + ".";

        return null;
    }

    private static string? ValidateDestination(
        JsonObject container,
        VoiceEscalationDestinationConfig destination,
        string ruleId,
        bool requireDomain)
    {
        if (string.Equals(destination.Type, "phone", StringComparison.OrdinalIgnoreCase))
        {
            if (container.ContainsKey("sip"))
                return $"Voice agent escalation rule '{ruleId}' phone destination cannot carry SIP values.";

            if (string.IsNullOrWhiteSpace(destination.Number) ||
                !SipDestinationHelper.IsE164(destination.Number))
                return $"Voice agent escalation rule '{ruleId}' phone number must be an E.164 number.";
            return null;
        }

        if (string.Equals(destination.Type, "sip", StringComparison.OrdinalIgnoreCase))
        {
            if (container.ContainsKey("phone"))
                return $"Voice agent escalation rule '{ruleId}' SIP destination cannot carry phone values.";

            if (SipDestinationHelper.Validate(
                    destination.SipTargetType,
                    destination.SipTargetValue,
                    destination.SipDomain,
                    requireDomain) is string sipError)
                return $"Voice agent escalation rule '{ruleId}': {sipError}";

            if (!string.IsNullOrEmpty(destination.Dtmf) && !SipDestinationHelper.IsValidDtmf(destination.Dtmf))
                return $"Voice agent escalation rule '{ruleId}' DTMF must use digits, * and #, with w pauses, and be at most {SipDestinationHelper.MaxDtmfLength} characters.";
            return null;
        }

        return $"Voice agent escalation rule '{ruleId}' destination type must be phone or sip.";
    }

    private static string ReadLegacyCondition(JsonObject? nodeConfig)
    {
        var condition = VoiceConfigJson.GetString(
            nodeConfig,
            VoiceAgentGraphHelpers.EscalationConditionKey)?.Trim();
        return string.IsNullOrEmpty(condition) ? LegacyCondition : condition;
    }

    private static List<VoiceEscalationRuleConfig> ReadRules(JsonArray? array)
    {
        var rules = new List<VoiceEscalationRuleConfig>();
        if (array is null)
            return rules;

        foreach (var item in array)
        {
            if (item is not JsonObject rule)
                continue;

            if (ReadDestination(rule) is not VoiceEscalationDestinationConfig destination)
                continue;

            rules.Add(new VoiceEscalationRuleConfig
            {
                Id = VoiceConfigJson.GetString(rule, "id")?.Trim() ?? string.Empty,
                Label = VoiceConfigJson.GetString(rule, "label")?.Trim() ?? string.Empty,
                Condition = VoiceConfigJson.GetString(rule, "condition")?.Trim() ?? string.Empty,
                Destination = destination,
                FallbackDestination = rule.TryGetPropertyValue("fallbackDestination", out var fallbackNode) &&
                    fallbackNode is JsonObject fallbackRule
                        ? ReadDestination(fallbackRule)
                        : null,
            });
        }

        return rules;
    }

    private static VoiceEscalationDestinationConfig? ReadDestination(JsonObject container)
    {
        var type = VoiceConfigJson.GetString(container, "type")?.Trim().ToLowerInvariant() ?? string.Empty;
        if (string.IsNullOrEmpty(type))
            return null;

        if (!string.Equals(type, "sip", StringComparison.OrdinalIgnoreCase))
        {
            var phone = container.TryGetPropertyValue("phone", out var phoneNode) && phoneNode is JsonObject phoneObject
                ? phoneObject
                : null;
            return new VoiceEscalationDestinationConfig
            {
                Type = type,
                Number = VoiceConfigJson.GetString(phone, "number")?.Trim(),
            };
        }

        var sip = container.TryGetPropertyValue("sip", out var sipNode) && sipNode is JsonObject sipObject
            ? sipObject
            : null;
        return new VoiceEscalationDestinationConfig
        {
            Type = type,
            SipTargetType = VoiceConfigJson.GetString(sip, "targetType")?.Trim().ToLowerInvariant(),
            SipTargetValue = VoiceConfigJson.GetString(sip, "targetValue")?.Trim(),
            SipDomain = VoiceConfigJson.GetString(sip, "sipDomain")?.Trim(),
            Dtmf = VoiceConfigJson.GetString(sip, "dtmf")?.Trim(),
        };
    }

    /// <summary>
    /// Reads a JSON array that may be stored either as an array or as a JSON string.
    /// </summary>
    public static JsonArray? ReadArray(JsonNode? value)
    {
        if (value is JsonArray array)
            return array;

        if (value is JsonValue jsonValue &&
            jsonValue.TryGetValue<string>(out var text) &&
            !string.IsNullOrWhiteSpace(text))
        {
            try
            {
                return JsonNode.Parse(text) as JsonArray;
            }
            catch (System.Text.Json.JsonException)
            {
                return null;
            }
        }

        return null;
    }

    private static JsonArray? GetArray(JsonObject? config, string key)
    {
        if (config is null || !config.TryGetPropertyValue(key, out var value))
            return null;
        return ReadArray(value);
    }

    private static string NormalizeFallback(string? fallback) =>
        string.IsNullOrWhiteSpace(fallback) ? "reprompt" : fallback.Trim().ToLowerInvariant();
}

internal static class VoiceConfigJson
{
    public static string? GetString(JsonObject? config, string key) =>
        config is not null && config.TryGetPropertyValue(key, out var value)
            ? ValueAsString(value)
            : null;

    public static bool? GetBool(JsonObject? config, string key)
    {
        if (config is null || !config.TryGetPropertyValue(key, out var value) || value is null)
            return null;

        if (value is JsonValue jsonValue && jsonValue.TryGetValue<bool>(out var boolean))
            return boolean;

        return bool.TryParse(ValueAsString(value), out var parsed) ? parsed : null;
    }

    private static string? ValueAsString(JsonNode? value)
    {
        if (value is null)
            return null;

        if (value is JsonValue jsonValue && jsonValue.TryGetValue<string>(out var text))
            return text;

        return value.ToString();
    }
}
