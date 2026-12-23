using System.Text.Json.Nodes;
using AspNetToolkit.Enums;
using WorkspaceAPIs.Entities;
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

        failures += Run("E2 mixed phone/SIP rules are valid, including a rule that relies on the tenant domain", () =>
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
                """), "acme.pstn.twilio.com"));
        });

        failures += Run("E3 more than ten rules are rejected", () =>
        {
            AssertContains("more than 10", VoiceEscalationRules.Validate(Config(RulesJson(11))));
        });

        failures += Run("E3b ten escalation rules are accepted", () =>
        {
            AssertNull(VoiceEscalationRules.Validate(Config(RulesJson(10))));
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

        failures += Run("E11 publish validation does not require a tenant telephony setting", () =>
        {
            AssertNull(VoiceEscalationRules.Validate(Config("[]")));

            var badDomain = Config("""
                [{
                  "id": "support", "type": "sip", "condition": "The caller needs help",
                  "sip": { "targetType": "queue", "targetValue": "7001", "sipDomain": "not a domain" }
                }]
                """);
            AssertContains("hostname", VoiceEscalationRules.Validate(badDomain));
        });

        failures += Run("E12 a SIP rule may rely on the tenant SIP domain, and must name one without it", () =>
        {
            var withoutDomain = Config("""
                [{
                  "id": "support", "type": "sip", "condition": "The caller needs help",
                  "sip": { "targetType": "queue", "targetValue": "7001" }
                }]
                """);
            AssertNull(VoiceEscalationRules.Validate(withoutDomain, "acme.pstn.twilio.com"));
            AssertContains("domain is required", VoiceEscalationRules.Validate(withoutDomain));

            var withOwnDomain = Config("""
                [{
                  "id": "support", "type": "sip", "condition": "The caller needs help",
                  "sip": { "targetType": "queue", "targetValue": "7001", "sipDomain": "support.pstn.twilio.com" }
                }]
                """);
            AssertNull(VoiceEscalationRules.Validate(withOwnDomain));
        });

        failures += Run("E13 a manager chain is rejected when a manager's engine is invalid", () =>
        {
            var levels = new[]
            {
                ManagerLevel("Billing Manager", "realtime", "openai", string.Empty),
            };

            var error = VoiceAgentManagerChainHelpers.ValidateManagerLevels(levels, EnabledModels);

            AssertContains("Billing Manager", error);
            AssertContains("requires a realtime provider and model", error);
        });

        failures += Run("E14 a manager chain is rejected when a manager's model is not enabled", () =>
        {
            var levels = new[]
            {
                ManagerLevel("Billing Manager", "realtime", "openai", "gpt-4o"),
            };

            var error = VoiceAgentManagerChainHelpers.ValidateManagerLevels(levels, EnabledModels);

            AssertContains("Billing Manager", error);
            AssertContains("not enabled for this tenant", error);
        });

        failures += Run("E15 a valid manager chain passes publish validation", () =>
        {
            var levels = new[]
            {
                ManagerLevel("Billing Manager", "realtime", "openai", "gpt-realtime"),
            };

            AssertNull(VoiceAgentManagerChainHelpers.ValidateManagerLevels(levels, EnabledModels));
            AssertNull(VoiceAgentManagerChainHelpers.ValidateManagerLevels([], EnabledModels));
        });

        failures += Run("E16 the ordered manager array wins over the legacy single target", () =>
        {
            var config = new JsonObject
            {
                [VoiceAgentGraphHelpers.ManagerAgentsKey] = new JsonArray("flow-a", " flow-b "),
                [VoiceAgentGraphHelpers.ManagerAgentKey] = "flow-legacy",
            };

            AssertSequence(
                ["flow-a", "flow-b"],
                VoiceAgentManagerChainHelpers.GetManagerTargets(config));
        });

        failures += Run("E17 the legacy single target is a one-item fallback", () =>
        {
            var config = new JsonObject
            {
                [VoiceAgentGraphHelpers.ManagerAgentKey] = " flow-legacy ",
            };

            AssertSequence(
                ["flow-legacy"],
                VoiceAgentManagerChainHelpers.GetManagerTargets(config));
            AssertSequence([], VoiceAgentManagerChainHelpers.GetManagerTargets(new JsonObject()));
        });

        failures += Run("E18 manager target and depth limits are ten", () =>
        {
            AssertEqual(10, VoiceAgentManagerChainHelpers.MaxManagerTargets);
            AssertEqual(10, VoiceAgentManagerChainHelpers.MaxManagerDepth);
        });

        failures += Run("E19 a valid last fallback support email passes validation", () =>
        {
            AssertNull(VoiceEscalationRules.Validate(Config(
                RulesJson(1),
                lastFallbackEnabled: true,
                lastFallbackEmail: " support@company.com ")));

            var config = Config(
                RulesJson(1),
                lastFallbackEnabled: true,
                lastFallbackEmail: "support@company.com");
            var read = VoiceEscalationRules.Read(config);
            AssertEqual(true, read.LastFallbackEnabled);
            AssertEqual("support@company.com", read.LastFallbackEmail);
        });

        failures += Run("E20 an enabled last fallback requires a valid support email", () =>
        {
            AssertContains("required", VoiceEscalationRules.Validate(Config(
                RulesJson(1),
                lastFallbackEnabled: true,
                lastFallbackEmail: "  ")));
            AssertContains("valid email", VoiceEscalationRules.Validate(Config(
                RulesJson(1),
                lastFallbackEnabled: true,
                lastFallbackEmail: "support@company")));
            AssertContains("254", VoiceEscalationRules.Validate(Config(
                RulesJson(1),
                lastFallbackEnabled: true,
                lastFallbackEmail: $"{new string('a', 243)}@company.com")));
            AssertContains("valid email", VoiceEscalationRules.Validate(Config(
                RulesJson(1),
                lastFallbackEnabled: true,
                lastFallbackEmail: "a@company.com;b@company.com")));
            AssertContains("valid email", VoiceEscalationRules.Validate(Config(
                RulesJson(1),
                lastFallbackEnabled: true,
                lastFallbackEmail: "support@.com")));
            AssertContains("valid email", VoiceEscalationRules.Validate(Config(
                RulesJson(1),
                lastFallbackEnabled: true,
                lastFallbackEmail: "support@company.com\u0080")));
        });

        failures += Run("E21 last fallback is skipped when disabled and absent by default", () =>
        {
            AssertNull(VoiceEscalationRules.Validate(Config(
                RulesJson(1),
                lastFallbackEnabled: true,
                lastFallbackEmail: "not-an-email",
                enabled: false)));
            AssertNull(VoiceEscalationRules.Validate(Config(
                RulesJson(1),
                lastFallbackEnabled: false,
                lastFallbackEmail: "not-an-email")));

            var read = VoiceEscalationRules.Read(Config(RulesJson(1)));
            AssertEqual(false, read.LastFallbackEnabled);
            AssertEqual(null, read.LastFallbackEmail);
        });

        Console.WriteLine($"\nResults: {(failures == 0 ? "ALL PASSED" : $"{failures} FAILED")}");
        return failures;
    }

    private static readonly (string Provider, string Model, string? Capability)[] EnabledModels =
    [
        ("openai", "gpt-realtime", "Realtime"),
    ];

    private static VoiceManagerLevel ManagerLevel(
        string name,
        string engineMode,
        string provider,
        string model) =>
        new()
        {
            Status = VoiceManagerLevelStatus.Ok,
            Version = new FlowVersion
            {
                FlowId = Guid.NewGuid(),
                ReactFlowObject = $$"""
                {
                  "nodes": [{
                    "id": "voice-node-1",
                    "type": "aiNode",
                    "data": {
                      "name": "{{VoiceAgentGraphHelpers.VoiceAgentNodeName}}",
                      "inputs": [
                        { "key": "{{VoiceAgentGraphHelpers.EngineModeKey}}", "value": "{{engineMode}}" },
                        {
                          "key": "{{VoiceAgentGraphHelpers.RealtimeVoiceKey}}",
                          "value": { "provider": "{{provider}}", "model": "{{model}}", "credential_name": "byok" }
                        }
                      ]
                    }
                  }],
                  "edges": []
                }
                """,
                Flow = new Flow
                {
                    Name = name,
                    Type = FlowTypesEnum.VoiceAgent,
                    TenantId = Guid.NewGuid(),
                },
            },
        };

    private static JsonObject Config(
        string? rulesJson,
        string fallback = "reprompt",
        bool enabled = true,
        string? destination = null,
        string? condition = null,
        bool lastFallbackEnabled = false,
        string? lastFallbackEmail = null)
    {
        var config = new JsonObject
        {
            [VoiceAgentGraphHelpers.EscalationEnabledKey] = enabled,
            [VoiceAgentGraphHelpers.EscalationFallbackKey] = fallback,
            [VoiceAgentGraphHelpers.EscalationLastFallbackEnabledKey] = lastFallbackEnabled,
        };
        if (rulesJson is not null)
            config[VoiceAgentGraphHelpers.EscalationRulesKey] = JsonNode.Parse(rulesJson);
        if (destination is not null)
            config[VoiceAgentGraphHelpers.EscalationDestinationKey] = destination;
        if (condition is not null)
            config[VoiceAgentGraphHelpers.EscalationConditionKey] = condition;
        if (lastFallbackEmail is not null)
            config[VoiceAgentGraphHelpers.EscalationLastFallbackEmailKey] = lastFallbackEmail;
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

    private static void AssertSequence(IReadOnlyList<string> expected, IReadOnlyList<string> actual)
    {
        if (!expected.SequenceEqual(actual))
            throw new InvalidOperationException(
                $"Expected [{string.Join(", ", expected)}], got [{string.Join(", ", actual)}].");
    }
}
