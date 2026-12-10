using System.Text.Json.Nodes;
using WorkspaceAPIs.Features.VoiceTelephony;
using WorkspaceAPIs.Helpers;

namespace ExecutorLibrary.Tests.VoiceAgent;

/// <summary>
/// Validates the VoiceAgent escalation publish rules in <see cref="VoiceEscalationRules"/>.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class VoiceAgentEscalationValidationHarness
{
    public static int Run()
    {
        var failures = 0;

        failures += Run("E1 legacy single-destination config remains valid", () =>
        {
            AssertNull(VoiceEscalationRules.Validate(Config(
                rulesJson: null,
                destination: "+60123456789",
                condition: "The caller asks for billing")));
        });

        failures += Run("E2 mixed phone/SIP rules are valid, including an agent-default SIP domain", () =>
        {
            AssertNull(VoiceEscalationRules.Validate(Config("""
                [
                  {
                    "id": "billing",
                    "type": "phone",
                    "label": "Billing",
                    "condition": "The caller asks about invoices",
                    "phone": { "number": "+60123456789" },
                    "fallbackDestination": {
                      "type": "sip",
                      "sip": { "targetType": "queue", "targetValue": "7001", "dtmf": "wwww7001#" }
                    }
                  },
                  {
                    "id": "support",
                    "type": "sip",
                    "label": "Support",
                    "condition": "The caller needs technical help",
                    "sip": { "targetType": "uri", "targetValue": "sip:support@acme.example.com" }
                  }
                ]
                """)));
        });

        failures += Run("E3 more than ten rules are rejected", () =>
        {
            AssertContains("more than 10", VoiceEscalationRules.Validate(Config(RulesJson(11))));
        });

        failures += Run("E4 duplicate rule ids are rejected", () =>
        {
            var rules = new JsonArray();
            rules.Add(PhoneRule("billing"));
            rules.Add(PhoneRule("BILLING"));
            AssertContains("more than once", VoiceEscalationRules.Validate(Config(rules.ToJsonString())));
        });

        failures += Run("E5 phone numbers must be E.164", () =>
        {
            AssertContains("E.164", VoiceEscalationRules.Validate(Config("""
                [{
                  "id": "billing", "type": "phone", "condition": "The caller asks for billing",
                  "phone": { "number": "0123" }
                }]
                """)));
        });

        failures += Run("E6 SIP targets and domains are validated", () =>
        {
            AssertContains("full sip:", VoiceEscalationRules.Validate(Config("""
                [{
                  "id": "support", "type": "sip", "condition": "The caller needs help",
                  "sip": { "targetType": "uri", "targetValue": "support@acme.example.com" }
                }]
                """)));
            AssertContains("not a valid hostname", VoiceEscalationRules.Validate(Config("""
                [{
                  "id": "support", "type": "sip", "condition": "The caller needs help",
                  "sip": { "targetType": "queue", "targetValue": "7001", "sipDomain": "not a domain" }
                }]
                """)));
        });

        failures += Run("E7 a fallback destination cannot have its own fallback", () =>
        {
            AssertContains("cannot have its own fallback", VoiceEscalationRules.Validate(Config("""
                [{
                  "id": "billing", "type": "phone", "condition": "The caller asks for billing",
                  "phone": { "number": "+60123456789" },
                  "fallbackDestination": {
                    "type": "phone", "phone": { "number": "+60198765432" },
                    "fallbackDestination": { "type": "phone", "phone": { "number": "+60111111111" } }
                  }
                }]
                """)));
        });

        failures += Run("E8 an unsupported spoken fallback is rejected with a rules array", () =>
        {
            AssertContains("not supported", VoiceEscalationRules.Validate(
                Config(RulesJson(1), fallback: "hangup")));
        });

        failures += Run("E9 a disabled escalation skips rule validation", () =>
        {
            AssertNull(VoiceEscalationRules.Validate(Config("""
                [{ "id": "billing", "type": "phone", "condition": "", "phone": { "number": "0123" } }]
                """, enabled: false)));
        });

        failures += Run("E10 legacy synthesis uses one phone rule when the array is absent or empty", () =>
        {
            var absent = VoiceEscalationRules.Read(Config(
                rulesJson: null,
                destination: "+60123456789",
                condition: "The caller asks for billing"));
            AssertEqual(1, absent.Rules.Count);
            AssertEqual("legacy", absent.Rules[0].Id);
            AssertEqual("phone", absent.Rules[0].Destination.Type);

            var empty = VoiceEscalationRules.Read(Config(
                rulesJson: "[]",
                destination: "+60123456789",
                condition: "The caller asks for billing"));
            AssertEqual(1, empty.Rules.Count);

            var cleared = VoiceEscalationRules.Read(Config(rulesJson: "[]"));
            AssertEqual(0, cleared.Rules.Count);
        });

        failures += Run("E11 telephony values are format-checked when escalation is enabled", () =>
        {
            var badCallerId = Config("[]");
            badCallerId[VoiceAgentGraphHelpers.TelephonyCallerIdKey] = "+123";
            AssertContains("E.164", VoiceEscalationRules.Validate(badCallerId));

            var badDomain = Config("[]");
            badDomain[VoiceAgentGraphHelpers.TelephonySipDomainKey] = "not a domain";
            AssertContains("hostname", VoiceEscalationRules.Validate(badDomain));

            var badSipFrom = Config("[]");
            badSipFrom[VoiceAgentGraphHelpers.TelephonySipFromNumberKey] = "123";
            AssertContains("E.164", VoiceEscalationRules.Validate(badSipFrom));
        });

        failures += Run("E12 a SIP rule needs its own or the agent SIP domain", () =>
        {
            var withoutDefault = Config("""
                [{
                  "id": "support", "type": "sip", "condition": "The caller needs help",
                  "sip": { "targetType": "queue", "targetValue": "7001" }
                }]
                """);
            withoutDefault.Remove(VoiceAgentGraphHelpers.TelephonySipDomainKey);
            AssertContains("domain is required", VoiceEscalationRules.Validate(withoutDefault));
        });

        Console.WriteLine($"\nResults: {(failures == 0 ? "ALL PASSED" : $"{failures} FAILED")}");
        return failures;
    }

    private static JsonObject Config(
        string? rulesJson,
        string fallback = "reprompt",
        bool enabled = true,
        string? destination = null,
        string? condition = null)
    {
        var config = new JsonObject
        {
            [VoiceAgentGraphHelpers.EscalationEnabledKey] = enabled,
            [VoiceAgentGraphHelpers.EscalationFallbackKey] = fallback,
            [VoiceAgentGraphHelpers.TelephonyCredentialNameKey] = "twilio-test",
            [VoiceAgentGraphHelpers.TelephonyCallerIdKey] = "+60111111111",
            [VoiceAgentGraphHelpers.TelephonySipDomainKey] = "acme.sip.twilio.com",
            [VoiceAgentGraphHelpers.TelephonySipFromNumberKey] = "+60122222222",
        };
        if (rulesJson is not null)
            config[VoiceAgentGraphHelpers.EscalationRulesKey] = JsonNode.Parse(rulesJson);
        if (destination is not null)
            config[VoiceAgentGraphHelpers.EscalationDestinationKey] = destination;
        if (condition is not null)
            config[VoiceAgentGraphHelpers.EscalationConditionKey] = condition;
        return config;
    }

    private static string RulesJson(int count)
    {
        var rules = new JsonArray();
        for (var index = 0; index < count; index++)
            rules.Add(PhoneRule($"rule-{index}"));
        return rules.ToJsonString();
    }

    private static JsonObject PhoneRule(string id) => new()
    {
        ["id"] = id,
        ["type"] = "phone",
        ["label"] = "Billing",
        ["condition"] = "The caller asks about invoices",
        ["phone"] = new JsonObject { ["number"] = "+60123456789" }
    };

    private static int Run(string name, Action test)
    {
        try
        {
            test();
            Console.WriteLine($"  PASS: {name}");
            return 0;
        }
        catch (Exception ex)
        {
            Console.WriteLine($"  FAIL: {name}");
            Console.WriteLine($"        {ex.Message}");
            return 1;
        }
    }

    private static void AssertEqual(object? expected, object? actual)
    {
        if (!Equals(expected, actual))
            throw new InvalidOperationException($"Expected '{expected}', got '{actual}'.");
    }

    private static void AssertNull(object? actual)
    {
        if (actual is not null)
            throw new InvalidOperationException($"Expected null, got '{actual}'.");
    }

    private static void AssertContains(string expected, string? actual)
    {
        if (actual is null || !actual.Contains(expected, StringComparison.Ordinal))
            throw new InvalidOperationException($"Expected a value containing '{expected}', got '{actual}'.");
    }
}
