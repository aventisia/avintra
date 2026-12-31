using System.Text.Json;
using System.Text.Json.Nodes;
using ExecutorLibrary.Models;
using WorkspaceAPIs.Features.VoiceSessions.DTOs;
using WorkspaceAPIs.Features.VoiceSessions.Service;
using WorkspaceAPIs.Helpers;

namespace ExecutorLibrary.Tests.VoiceAgent;

/// <summary>
/// Validates pure VoiceAgent settings resolution.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class VoiceAgentSettingsFactoryHarness
{
    public static int Run()
    {
        var failures = 0;

        failures += Run("AI-first introduction and spoken guidance", () =>
        {
            var settings = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""
                {
                  "__FirstSpeaker__Voice": "ai",
                  "__Introduction__Voice": "Hello {{name}}.",
                  "__Goal__Voice": "Help {{name}}.",
                  "__VariablesEnabled__Voice": true,
                  "__Variables__Voice": { "name": "Aventisia" }
                }
                """));

            AssertEqual("ai", settings.FirstSpeaker);
            AssertEqual("Hello Aventisia.", settings.Introduction);
            AssertContains("Goal:\nHelp Aventisia.", settings.Persona.SystemPrompt);
            AssertContains(VoiceAgentSettingsFactory.SpokenStyleGuidance, settings.Persona.SystemPrompt);
        });

        failures += Run("Human-first sessions do not introduce themselves", () =>
        {
            var settings = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""
                {
                  "__FirstSpeaker__Voice": "human",
                  "__Introduction__Voice": "Do not speak yet."
                }
                """));

            AssertEqual("human", settings.FirstSpeaker);
            AssertEqual(null, settings.Introduction);
        });

        failures += Run("Identity reports the primary and manager depth", () =>
        {
            var flowId = Guid.NewGuid();
            var versionId = Guid.NewGuid();
            var settings = Create(versionId, flowId, "Reception", Parse("{}"));

            var primary = VoiceAgentSettingsFactory.CreateIdentity(settings, 0);
            var manager = VoiceAgentSettingsFactory.CreateIdentity(settings, 1);

            AssertEqual(flowId, primary.Id);
            AssertEqual("Reception", primary.Name);
            AssertEqual(versionId, primary.VersionId);
            AssertEqual("primary", primary.Role);
            AssertEqual(0, primary.Depth);
            AssertEqual("manager", manager.Role);
            AssertEqual(1, manager.Depth);
        });

        failures += Run("Effective manager keeps the primary engine and takes the manager answer surface", () =>
        {
            var primary = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Support Agent",
                Parse("""
                {
                  "__EngineMode__Voice": "realtime",
                  "__FirstSpeaker__Voice": "ai",
                  "__Introduction__Voice": "Hello.",
                  "__Goal__Voice": "Support.",
                  "__ToolsConfig__Voice": [{ "tool": "support", "actions": [{ "action": "ticket" }] }],
                  "__KbConfig__Voice": { "knowledgeBase": ["support-kb"], "numberOfChunks": 5 },
                  "__SkillsConfig__Voice": { "skills": ["support-skill"] },
                  "__MemoryConfig__Voice": { "maxDataStored": 4 },
                  "__Variables__Voice": { "plan": "free" }
                }
                """),
                "voice-tenant");
            var manager = VoiceAgentSettingsFactory.CreateManager(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Billing Manager",
                Parse("""
                {
                  "__Goal__Voice": "Billing.",
                  "__ToolsConfig__Voice": [{ "tool": "billing", "actions": [{ "action": "refund" }] }],
                  "__KbConfig__Voice": { "knowledgeBase": ["billing-kb"], "numberOfChunks": 3 },
                  "__SkillsConfig__Voice": { "skills": ["billing-skill"] },
                  "__MemoryConfig__Voice": { "maxDataStored": 6 },
                  "__Variables__Voice": { "plan": "pro" },
                  "__PronunciationEnabled__Voice": true,
                  "__Pronunciation__Voice": [{ "term": "ACME", "pronunciation": "ack-me" }]
                }
                """));

            var effective = VoiceAgentSettingsFactory.CreateEffective(primary, manager);

            AssertEqual(null, manager.EngineMode);
            AssertEqual(null, manager.Llm);
            AssertEqual(null, manager.Realtime);
            AssertEqual(manager.FlowId, effective.FlowId);
            AssertEqual(manager.FlowVersionId, effective.FlowVersionId);
            AssertEqual("Billing Manager", effective.AgentName);
            AssertEqual("realtime", effective.EngineMode);
            AssertEqual("ai", effective.FirstSpeaker);
            AssertEqual(null, effective.Introduction);
            AssertEqual("voice-tenant", effective.TenantContainer);
            AssertEqual("Billing.", effective.Persona.Goal);
            AssertEqual("billing", effective.Tools[0].Tool);
            AssertEqual("billing-kb", effective.KnowledgeBase.Names[0]);
            AssertEqual(3, effective.KnowledgeBase.TopK);
            AssertEqual("billing-skill", effective.Skills[0]);
            AssertEqual(6, effective.Memory.MaxShortTermTurns);
            AssertEqual("pro", effective.Variables["plan"]);
            AssertEqual("ACME", effective.Pronunciations[0].Term);
            AssertEqual(primary.Llm.Provider, effective.Llm.Provider);
            AssertEqual(primary.Realtime.Model, effective.Realtime.Model);
        });

        failures += Run("Manager engine fields come from the manager's published node", () =>
        {
            var primary = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Support Agent",
                Parse("""
                {
                  "__EngineMode__Voice": "pipeline",
                  "__ModelConfig__Voice": { "provider": "openai", "model": "gpt-4o-mini" },
                  "__ModelConfig__SpeechToText": { "provider": "elevenlabs", "model": "scribe_v2" },
                  "__ModelConfig__TextToSpeech": { "provider": "elevenlabs", "model": "eleven_flash_v2" },
                  "__VoiceConfig__TextToSpeech": { "voice": "primary-voice", "language": "en", "speed": 1 }
                }
                """),
                "voice-tenant");
            var manager = VoiceAgentSettingsFactory.CreateManager(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Realtime Manager",
                Parse("""
                {
                  "__EngineMode__Voice": "realtime",
                  "__ModelConfig__RealtimeVoice": { "provider": "openai", "model": "gpt-realtime", "credential_name": "byok" },
                  "__VoiceConfig__TextToSpeech": { "voice": "manager-voice", "language": "ms", "speed": 1.2 }
                }
                """));

            AssertEqual("realtime", manager.EngineMode);
            AssertEqual("gpt-realtime", manager.Realtime?.Model);
            AssertEqual("byok", manager.Realtime?.CredentialName);
            AssertEqual("manager-voice", manager.TtsVoice?.Voice);
            AssertEqual(null, manager.Llm);

            var effective = VoiceAgentSettingsFactory.CreateEffective(primary, manager);

            AssertEqual("realtime", effective.EngineMode);
            AssertEqual("gpt-realtime", effective.Realtime.Model);
            AssertEqual("manager-voice", effective.TtsVoice.Voice);
            AssertEqual("gpt-4o-mini", effective.Llm.Model);
        });

        failures += Run("Manager from the blank template inherits the primary engine and voice", () =>
        {
            var primary = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Support Agent",
                Parse("""
                {
                  "__EngineMode__Voice": "realtime",
                  "__FirstSpeaker__Voice": "ai",
                  "__Introduction__Voice": "Hello.",
                  "__ModelConfig__RealtimeVoice": { "provider": "openai", "model": "gpt-realtime", "credential_name": "byok" },
                  "__VoiceConfig__TextToSpeech": { "voice": "primary-voice", "language": "en", "speed": 1 }
                }
                """));
            var manager = VoiceAgentSettingsFactory.CreateManager(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Template Manager",
                Parse("""
                {
                  "__ModelConfig__Voice": { "provider": "", "credential_name": "", "model": "", "max_output_tokens": null, "reasoning_effort": "low" },
                  "__ModelConfig__SpeechToText": { "provider": "", "credential_name": "", "model": "", "max_output_tokens": null },
                  "__ModelConfig__TextToSpeech": { "provider": "", "credential_name": "", "model": "", "max_output_tokens": null },
                  "__ModelConfig__RealtimeVoice": { "provider": "", "credential_name": "", "model": "", "max_output_tokens": null, "reasoning_effort": "medium" },
                  "__VoiceConfig__TextToSpeech": { "language": "en", "voice": "", "speed": 1 },
                  "__Goal__Voice": "Billing."
                }
                """));

            AssertEqual(null, manager.EngineMode);
            AssertEqual(null, manager.Llm);
            AssertEqual(null, manager.Stt);
            AssertEqual(null, manager.Tts);
            AssertEqual(null, manager.Realtime);
            AssertEqual(null, manager.TtsVoice);

            var effective = VoiceAgentSettingsFactory.CreateEffective(primary, manager);

            AssertEqual("realtime", effective.EngineMode);
            AssertEqual("gpt-realtime", effective.Realtime.Model);
            AssertEqual("primary-voice", effective.TtsVoice.Voice);
            AssertEqual(null, effective.Introduction);
            AssertEqual("Billing.", effective.Persona.Goal);
        });

        failures += Run("Persisted identity is read from metadata.agent", () =>
        {
            AssertEqual(null, VoiceAgentIdentityHelpers.ReadDepth(null));
            AssertEqual(null, VoiceAgentIdentityHelpers.ReadDepth(
                JsonDocument.Parse("""{ "name": "no agent" }""")));
            AssertEqual(null, VoiceAgentIdentityHelpers.ReadDepth(
                JsonDocument.Parse("""{ "agent": { "depth": "1" } }""")));
            AssertEqual(null, VoiceAgentIdentityHelpers.ReadDepth(
                JsonDocument.Parse("""{ "agent": { "depth": 11 } }""")));
            AssertEqual(0, VoiceAgentIdentityHelpers.ReadDepth(
                JsonDocument.Parse("""{ "agent": { "depth": 0 } }""")));
            AssertEqual(1, VoiceAgentIdentityHelpers.ReadDepth(
                JsonDocument.Parse("""{ "agent": { "depth": 1 } }""")));
            AssertEqual(6, VoiceAgentIdentityHelpers.ReadDepth(
                JsonDocument.Parse("""{ "agent": { "depth": 6 } }""")));
            AssertEqual(10, VoiceAgentIdentityHelpers.ReadDepth(
                JsonDocument.Parse("""{ "agent": { "depth": 10 } }""")));

            AssertEqual(null, VoiceAgentIdentityHelpers.ReadAgentId(null));
            AssertEqual(null, VoiceAgentIdentityHelpers.ReadAgentId(
                JsonDocument.Parse("""{ "agent": { "id": "  " } }""")));
            AssertEqual("flow-manager", VoiceAgentIdentityHelpers.ReadAgentId(
                JsonDocument.Parse("""{ "agent": { "id": " flow-manager " } }""")));
        });

        failures += Run("Variables resolve unless explicitly disabled", () =>
        {
            var disabled = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__Goal__Voice": "Hello {{name}}", "__VariablesEnabled__Voice": false, "__Variables__Voice": { "name": "Ada" } }"""));
            var enabledByDefault = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__Goal__Voice": "Hello {{name}}", "__Variables__Voice": { "name": "Ada" } }"""));
            var missing = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""
                {
                  "__VariablesEnabled__Voice": true,
                  "__Goal__Voice": "Hello {{name}} and {{missing}}",
                  "__Variables__Voice": { "name": "Ada" }
                }
                """));

            var noVariables = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("{ \"__Goal__Voice\": \"Hello {{name}}\" }"));

            AssertEqual("Hello {{name}}", disabled.Persona.Goal);
            AssertEqual("Hello Ada", enabledByDefault.Persona.Goal);
            AssertEqual("Hello Ada and {{missing}}", missing.Persona.Goal);
            AssertEqual("Hello {{name}}", noVariables.Persona.Goal);
        });

        failures += Run("Engine latency and noise settings resolve with conservative defaults", () =>
        {
            var defaults = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("{}"));

            AssertEqual(false, defaults.PreemptiveGeneration);
            AssertEqual("none", defaults.NoiseCancellation);

            var configured = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__PreemptiveGeneration__Voice": true, "__NoiseCancellation__Voice": " Auto " }"""));

            AssertEqual(true, configured.PreemptiveGeneration);
            AssertEqual("auto", configured.NoiseCancellation);

            var unknown = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__NoiseCancellation__Voice": "aggressive" }"""));

            AssertEqual("none", unknown.NoiseCancellation);

            var enhanced = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__NoiseCancellation__Voice": " Standard " }"""));

            AssertEqual("standard", enhanced.NoiseCancellation);

            var telephony = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__NoiseCancellation__Voice": "telephony" }"""));

            AssertEqual("none", telephony.NoiseCancellation);
        });

        failures += Run("Call recording defaults off and resolves the toggle", () =>
        {
            var defaults = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("{}"));
            var configured = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__CallRecording__Voice": true }"""),
                "voice-tenant");
            var malformed = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__CallRecording__Voice": "not-a-bool" }"""));
            var consentRequired = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__CallRecordingConsentRequired__Voice": false }"""));
            var consentDefaultsOn = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("{}"));

            AssertEqual(false, defaults.CallRecording);
            AssertEqual(true, configured.CallRecording);
            AssertEqual(false, malformed.CallRecording);
            AssertEqual(false, consentRequired.CallRecordingConsentRequired);
            AssertEqual(true, consentDefaultsOn.CallRecordingConsentRequired);
            AssertEqual("", defaults.TenantContainer);
            AssertEqual("voice-tenant", configured.TenantContainer);
        });

        failures += Run("Escalation resolves SIP destinations from the tenant SIP domain without leaking telephony", () =>
        {
            var settings = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""
                {
                  "__EscalationEnabled__Voice": true,
                  "__EscalationRules__Voice": [
                    {
                      "id": "queue", "type": "sip", "label": "Queue", "condition": "Billing",
                      "sip": { "targetType": "queue", "targetValue": "7001", "dtmf": "wwww7001#" }
                    },
                    {
                      "id": "did", "type": "sip", "label": "DID", "condition": "Sales",
                      "sip": { "targetType": "did", "targetValue": "+60333333333" }
                    },
                    {
                      "id": "uri", "type": "sip", "label": "URI", "condition": "Support",
                      "sip": {
                        "targetType": "uri",
                        "targetValue": "sip:support@acme.example.com",
                        "sipDomain": "ignored.example.com"
                      }
                    },
                    {
                      "id": "rule-domain", "type": "sip", "label": "Rule domain",
                      "condition": "Escalations",
                      "sip": {
                        "targetType": "extension", "targetValue": "101",
                        "sipDomain": "eu.sip.twilio.com"
                      }
                    }
                  ],
                  "__EscalationFallback__Voice": "message",
                  "__EscalationFallbackMessage__Voice": "No one is free.",
                  "__EscalationLastFallbackEnabled__Voice": true,
                  "__EscalationLastFallbackEmail__Voice": " support@company.com "
                }
                """));

            AssertEqual(true, settings.Escalation.Enabled);
            AssertEqual(true, settings.Escalation.LastFallback.Enabled);
            AssertEqual("support@company.com", settings.Escalation.LastFallback.Email);
            AssertEqual(4, settings.Escalation.Rules.Count);
            AssertEqual("sip:7001@acme.sip.twilio.com", settings.Escalation.Rules[0].Sip!.SipCallTo);
            AssertEqual("wwww7001#", settings.Escalation.Rules[0].Sip!.Dtmf);
            AssertEqual("sip:60333333333@acme.sip.twilio.com", settings.Escalation.Rules[1].Sip!.SipCallTo);
            AssertEqual("sip:support@acme.example.com", settings.Escalation.Rules[2].Sip!.SipCallTo);
            AssertEqual("sip:101@eu.sip.twilio.com", settings.Escalation.Rules[3].Sip!.SipCallTo);
            AssertEqual("message", settings.Escalation.Fallback);
            AssertEqual("No one is free.", settings.Escalation.FallbackMessage);

            var json = JsonSerializer.Serialize(settings);
            AssertEqual(false, json.Contains("twilio-production", StringComparison.Ordinal));
            AssertEqual(false, json.Contains("+60111111111", StringComparison.Ordinal));
            AssertEqual(false, json.Contains("+60122222222", StringComparison.Ordinal));
            AssertEqual(false, json.Contains("\"telephony\"", StringComparison.Ordinal));

            var unanswered = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""
                {
                  "__EscalationEnabled__Voice": true,
                  "__EscalationRules__Voice": [
                    {
                      "id": "queue", "type": "sip", "label": "Queue", "condition": "Billing",
                      "sip": { "targetType": "queue", "targetValue": "7001" }
                    },
                    {
                      "id": "uri", "type": "sip", "label": "URI", "condition": "Support",
                      "sip": { "targetType": "uri", "targetValue": "sip:support@acme.example.com" }
                    }
                  ],
                  "__EscalationFallback__Voice": "reprompt"
                }
                """),
                tenantSipDomain: "");

            AssertEqual(2, unanswered.Escalation.Rules.Count);
            AssertEqual("", unanswered.Escalation.Rules[0].Sip!.SipCallTo);
            AssertEqual("sip:support@acme.example.com", unanswered.Escalation.Rules[1].Sip!.SipCallTo);

            var legacy = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""
                {
                  "__EscalationEnabled__Voice": true,
                  "__EscalationDestination__Voice": "+60123456789",
                  "__EscalationCondition__Voice": "The caller asks for billing."
                }
                """));

            AssertEqual(1, legacy.Escalation.Rules.Count);
            AssertEqual("legacy", legacy.Escalation.Rules[0].Id);
            AssertEqual("phone", legacy.Escalation.Rules[0].Type);
            AssertEqual("+60123456789", legacy.Escalation.Rules[0].Phone!.Number);
        });

        failures += Run("Malformed pronunciation entries are ignored", () =>
        {
            var settings = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""
                {
                  "__PronunciationEnabled__Voice": true,
                  "__Pronunciation__Voice": [
                    { "term": "API", "pronunciation": "A P I" },
                    { "term": "", "pronunciation": "missing term" },
                    { "term": "missing pronunciation" },
                    "not an object"
                  ]
                }
                """));

            AssertEqual(1, settings.Pronunciations.Count);
            AssertEqual("API", settings.Pronunciations[0].Term);
        });

        failures += Run("Redaction settings resolve from the voice node", () =>
        {
            var defaults = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("{}"));

            AssertEqual(true, defaults.Redaction.TranscriptEnabled);
            AssertEqual(true, defaults.Redaction.RecordingEnabled);
            AssertEqual(0, defaults.Redaction.Categories.Count);
            AssertEqual(null, defaults.Redaction.Ai.Provider);

            var configured = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""
                {
                  "__RedactionTranscriptEnabled__Voice": false,
                  "__RedactionRecordingEnabled__Voice": true,
                  "__RedactionCategories__Voice": ["email", "passport", "email"],
                  "__ModelConfig__Redaction": {
                    "provider": "openai",
                    "model": "gpt-4o-mini",
                    "credential_name": "redaction-key"
                  }
                }
                """));

            AssertEqual(false, configured.Redaction.TranscriptEnabled);
            AssertEqual(true, configured.Redaction.RecordingEnabled);
            AssertEqual(2, configured.Redaction.Categories.Count);
            AssertEqual("email", configured.Redaction.Categories[0].Name);
            AssertEqual("passport", configured.Redaction.Categories[1].Name);
            AssertEqual("openai", configured.Redaction.Ai.Provider);
            AssertEqual("gpt-4o-mini", configured.Redaction.Ai.Model);
            AssertEqual("redaction-key", configured.Redaction.Ai.CredentialName);

            var empty = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Reception",
                Parse("""{ "__RedactionCategories__Voice": [] }"""));

            AssertEqual(0, empty.Redaction.Categories.Count);
        });

        failures += Run("Webhook redaction policy reads the persisted voice node", () =>
        {
            const string graph = """
            {
              "nodes": [
                {
                  "id": "voice",
                  "type": "aiNode",
                  "data": {
                    "name": "CreateVoiceAIAgent",
                    "inputs": [
                      { "key": "__RedactionTranscriptEnabled__Voice", "value": false },
                      { "key": "__RedactionCategories__Voice", "value": ["phone"] }
                    ]
                  }
                }
              ],
              "edges": []
            }
            """;

            var policy = VoiceAgentGraphHelpers.GetRedactionSettings(graph);

            AssertEqual(false, policy.TranscriptEnabled);
            AssertEqual(true, policy.RecordingEnabled);
            AssertEqual("phone", policy.Categories[0].Name);
            AssertEqual(1, policy.Categories.Count);
        });

        failures += Run("Legacy redaction opt-out disables both paths", () =>
        {
            const string graph = """
            {
              "nodes": [
                {
                  "id": "voice",
                  "type": "aiNode",
                  "data": {
                    "name": "CreateVoiceAIAgent",
                    "inputs": [
                      { "key": "__RedactionEnabled__Voice", "value": false }
                    ]
                  }
                }
              ],
              "edges": []
            }
            """;

            var policy = VoiceAgentGraphHelpers.GetRedactionSettings(graph);

            AssertEqual(false, policy.TranscriptEnabled);
            AssertEqual(false, policy.RecordingEnabled);
            AssertEqual(false, policy.Enabled);
        });

        failures += Run("Legacy enabled agent with empty categories keeps the legacy set", () =>
        {
            const string graph = """
            {
              "nodes": [
                {
                  "id": "voice",
                  "type": "aiNode",
                  "data": {
                    "name": "CreateVoiceAIAgent",
                    "inputs": [
                      { "key": "__RedactionEnabled__Voice", "value": true },
                      { "key": "__RedactionCategories__Voice", "value": [] }
                    ]
                  }
                }
              ],
              "edges": []
            }
            """;

            var policy = VoiceAgentGraphHelpers.GetRedactionSettings(graph);

            AssertEqual(5, policy.Categories.Count);
            AssertEqual("email", policy.Categories[0].Name);
            AssertEqual("iban", policy.Categories[4].Name);
        });

        failures += Run("Redaction validation rejects a non-category item", () =>
        {
            const string graph = """
            {
              "nodes": [
                {
                  "id": "voice",
                  "type": "aiNode",
                  "data": {
                    "name": "CreateVoiceAIAgent",
                    "inputs": [
                      { "key": "__RedactionCategories__Voice", "value": ["email", 123] }
                    ]
                  }
                }
              ],
              "edges": []
            }
            """;

            var parsed = VoiceAgentGraphHelpers.TryParseFlow(graph);

            AssertEqual(
                "Every redaction category needs a name.",
                VoiceAgentGraphHelpers.ValidateVoiceAgentRedaction(parsed));
        });

        failures += Run("Redaction validation rejects duplicate category names", () =>
        {
            const string graph = """
            {
              "nodes": [
                {
                  "id": "voice",
                  "type": "aiNode",
                  "data": {
                    "name": "CreateVoiceAIAgent",
                    "inputs": [
                      {
                        "key": "__RedactionCategories__Voice",
                        "value": [{ "name": "Email" }, { "name": "email" }]
                      }
                    ]
                  }
                }
              ],
              "edges": []
            }
            """;

            var parsed = VoiceAgentGraphHelpers.TryParseFlow(graph);

            AssertEqual(
                "Redaction category \"email\" is listed more than once.",
                VoiceAgentGraphHelpers.ValidateVoiceAgentRedaction(parsed));
        });

        failures += Run("Redaction validation requires a model when enabled with categories", () =>
        {
            var parsed = VoiceNodeFlow(
                """{ "key": "__RedactionCategories__Voice", "value": [{ "name": "Email" }] }""");

            AssertEqual(
                "Voice agent redaction needs a model. Pick a provider and model, or turn personal data redaction off.",
                VoiceAgentGraphHelpers.ValidateVoiceAgentRedaction(parsed));
        });

        failures += Run("Redaction validation requires a model for a legacy enabled agent", () =>
        {
            var parsed = VoiceNodeFlow(
                """{ "key": "__RedactionEnabled__Voice", "value": true }""");

            AssertEqual(
                "Voice agent redaction needs a model. Pick a provider and model, or turn personal data redaction off.",
                VoiceAgentGraphHelpers.ValidateVoiceAgentRedaction(parsed));
        });

        failures += Run("Redaction validation accepts a configured model", () =>
        {
            var parsed = VoiceNodeFlow("""
                { "key": "__RedactionCategories__Voice", "value": [{ "name": "Email" }] },
                {
                  "key": "__ModelConfig__Redaction",
                  "value": { "provider": "openai", "model": "gpt-4o-mini", "credential_name": "" }
                }
                """);

            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentRedaction(parsed));
        });

        failures += Run("Redaction validation accepts no model when nothing is protected", () =>
        {
            var disabled = VoiceNodeFlow("""
                { "key": "__RedactionTranscriptEnabled__Voice", "value": false },
                { "key": "__RedactionRecordingEnabled__Voice", "value": false },
                { "key": "__RedactionCategories__Voice", "value": [{ "name": "Email" }] }
                """);
            var empty = VoiceNodeFlow(
                """{ "key": "__RedactionCategories__Voice", "value": [] }""");

            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentRedaction(disabled));
            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentRedaction(empty));
        });

        failures += Run("Redaction model checks are skipped when redaction is off", () =>
        {
            var parsed = VoiceNodeFlow("""
                { "key": "__EngineMode__Voice", "value": "realtime" },
                { "key": "__RedactionTranscriptEnabled__Voice", "value": false },
                { "key": "__RedactionRecordingEnabled__Voice", "value": false },
                {
                  "key": "__ModelConfig__Redaction",
                  "value": { "provider": "openai", "model": "" }
                }
                """);

            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentModelsEnabled(parsed, []));
        });

        failures += Run("Tenant model checks require a redaction model when categories are set", () =>
        {
            var parsed = VoiceNodeFlow(
                """{ "key": "__RedactionCategories__Voice", "value": [{ "name": "Email" }] }""");

            AssertEqual(
                "Voice agent redaction needs a model. Pick a provider and model, or turn personal data redaction off.",
                VoiceAgentGraphHelpers.ValidateVoiceAgentModelsEnabled(parsed, []));
        });

        failures += Run("Redaction model lookup ignores key casing", () =>
        {
            const string graph = """
            {
              "nodes": [
                {
                  "id": "voice",
                  "type": "aiNode",
                  "data": {
                    "name": "CreateVoiceAIAgent",
                    "inputs": [
                      { "key": "__RedactionCategories__Voice", "value": ["email"] },
                      {
                        "key": "__modelconfig__redaction",
                        "value": { "provider": "openai", "model": "gpt-4o-mini" }
                      }
                    ]
                  }
                }
              ],
              "edges": []
            }
            """;

            var policy = VoiceAgentGraphHelpers.GetRedactionSettings(graph);

            AssertEqual("openai", policy.Ai!.Provider);
            AssertEqual("gpt-4o-mini", policy.Ai!.Model);
        });

        failures += Run("Voice node extraction fails closed when missing", () =>
        {
            var parsed = new ReactFlowDataModel
            {
                Nodes =
                [
                    new ReactFlowNodeModel
                    {
                        Id = "chat-node",
                        Type = "aiNode",
                        Data = new ReactFlowNodeData { Name = "CreateConversationAIAgent" },
                    }
                ]
            };

            AssertEqual(null, VoiceAgentGraphHelpers.GetVoiceAgentNodeConfig(parsed));
        });

        failures += Run("Partial manager model override keeps the primary provider and model", () =>
        {
            var primary = Create(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Support Agent",
                Parse("""
                {
                  "__EngineMode__Voice": "pipeline",
                  "__ModelConfig__Voice": { "provider": "openai", "model": "gpt-4o-mini", "credential_name": "byok", "max_output_tokens": 512, "reasoning_effort": "low" },
                  "__ModelConfig__SpeechToText": { "provider": "elevenlabs", "model": "scribe_v2" },
                  "__ModelConfig__TextToSpeech": { "provider": "elevenlabs", "model": "eleven_flash_v2" }
                }
                """));
            var manager = VoiceAgentSettingsFactory.CreateManager(
                Guid.NewGuid(),
                Guid.NewGuid(),
                "Tuning Manager",
                Parse("""
                {
                  "__ModelConfig__Voice": { "max_output_tokens": 256, "reasoning_effort": "high" }
                }
                """));

            AssertEqual(256, manager.Llm?.MaxOutputTokens);
            AssertEqual("high", manager.Llm?.ReasoningEffort);

            var effective = VoiceAgentSettingsFactory.CreateEffective(primary, manager);

            AssertEqual("openai", effective.Llm.Provider);
            AssertEqual("gpt-4o-mini", effective.Llm.Model);
            AssertEqual("byok", effective.Llm.CredentialName);
            AssertEqual(256, effective.Llm.MaxOutputTokens);
            AssertEqual("high", effective.Llm.ReasoningEffort);
            AssertEqual("scribe_v2", effective.Stt.Model);
        });

        failures += Run("Transcript webhook requires https URL and optional secret minimum when enabled", () =>
        {
            var enabledNoUrl = VoiceNodeFlow(
                """{ "key": "__TranscriptWebhookEnabled__Voice", "value": true }""");
            var httpUrl = VoiceNodeFlow("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "http://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": "plain-secret-123456" }
                """);
            var shortSecret = VoiceNodeFlow("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": "short-secret" }
                """);
            var urlOnly = VoiceNodeFlow("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" }
                """);
            var userInfoUrl = VoiceNodeFlow("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://user:pass@example.com/hook" }
                """);

            AssertContains("URL is required", VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(enabledNoUrl));
            AssertContains("https URL", VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(httpUrl));
            AssertContains("https URL", VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(userInfoUrl));
            AssertContains("at least 16 characters", VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(shortSecret));
            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(urlOnly));
            AssertEqual(null, VoiceAgentGraphHelpers.GetTranscriptWebhookSecret("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" }
                """));
        });

        failures += Run("Transcript webhook validation accepts https URL with optional plain signing secret", () =>
        {
            var flowJson = VoiceNodeFlowJson("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": "plain-secret-123456" }
                """);
            var parsed = VoiceAgentGraphHelpers.TryParseFlow(flowJson)!;

            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(parsed));
            AssertEqual("plain-secret-123456", VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(flowJson));
            AssertEqual("https://example.com/hook", VoiceAgentGraphHelpers.GetTranscriptWebhookUrl(flowJson));
            AssertEqual(true, VoiceAgentGraphHelpers.IsTranscriptWebhookEnabled(flowJson));
        });

        failures += Run("Transcript webhook validation accepts the 16-character secret minimum and rejects shorter", () =>
        {
            var exact = VoiceNodeFlow("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": "0123456789abcdef" }
                """);
            var oneShort = VoiceNodeFlow("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": "0123456789abcde" }
                """);

            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(exact));
            AssertContains("at least 16 characters", VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(oneShort));
        });

        failures += Run("Transcript webhook disabled without URL is valid and secret stays readable", () =>
        {
            var disabled = VoiceNodeFlow("""{ "key": "__TranscriptWebhookEnabled__Voice", "value": false }""");
            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(disabled));

            var legacyJson = VoiceNodeFlowJson("""
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": " legacy-secret-value " }
                """);
            AssertEqual(" legacy-secret-value ", VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(legacyJson));
            AssertEqual("https://example.com/hook", VoiceAgentGraphHelpers.GetTranscriptWebhookUrl(legacyJson));
            AssertEqual(true, VoiceAgentGraphHelpers.IsTranscriptWebhookEnabled(legacyJson));
        });

        failures += Run("Transcript webhook validates the signing secret even when the webhook is disabled and preserves exact whitespace", () =>
        {
            var disabledShort = VoiceNodeFlow("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": false },
                { "key": "__TranscriptWebhookSecret__Voice", "value": "short" }
                """);
            var rawMinimum = VoiceNodeFlowJson("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": "123456789012345 " }
                """);

            AssertContains("at least 16 characters", VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(disabledShort));
            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(
                VoiceAgentGraphHelpers.TryParseFlow(rawMinimum)!));
            AssertEqual("123456789012345 ", VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(rawMinimum));
        });

        failures += Run("Transcript webhook without a toggle keeps legacy blank-URL publish valid", () =>
        {
            var legacyNoWebhook = VoiceNodeFlow("""
                { "key": "__TranscriptWebhookSecret__Voice", "value": "plain-secret-123456" }
                """);
            var legacyWithUrl = VoiceNodeFlow("""
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": "plain-secret-123456" }
                """);

            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(legacyNoWebhook));
            AssertEqual(null, VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(legacyWithUrl));
            AssertContains(
                "URL is required",
                VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(
                    VoiceNodeFlow("""{ "key": "__TranscriptWebhookEnabled__Voice", "value": true }""")));
        });

        failures += Run("Transcript webhook rejects legacy credential-reference secret values", () =>
        {
            var legacyJson = VoiceNodeFlowJson("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": { "credential_name": "Billing signer" } }
                """);
            var legacyFlow = VoiceAgentGraphHelpers.TryParseFlow(legacyJson)!;
            var plaintextJson = VoiceNodeFlowJson("""
                { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                { "key": "__TranscriptWebhookSecret__Voice", "value": "plain-secret-123456" }
                """);

            AssertContains(
                "re-entered as plain text",
                VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(legacyFlow));
            AssertEqual(null, VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(legacyJson));
            AssertEqual(true, VoiceAgentGraphHelpers.HasUnsupportedTranscriptWebhookSecret(legacyJson));
            AssertEqual(false, VoiceAgentGraphHelpers.HasUnsupportedTranscriptWebhookSecret(plaintextJson));
        });

        failures += Run("Analysis is off by default and drops incomplete items at run time", () =>
        {
            AssertEqual(false, VoiceAgentAnalysisHelpers.Read(Parse("{}")).Enabled);

            var settings = VoiceAgentAnalysisHelpers.Read(AnalysisConfig(
                criteria: """[{ "statement": " Order found " }, { "statement": "" }]""",
                fields: """[{ "name": "Topic", "type": "list", "description": "Topic", "options": ["A", "a"] }]"""));

            AssertEqual(true, settings.Enabled);
            AssertEqual("openai", settings.Provider);
            AssertEqual(6, settings.Results.Count);
            AssertEqual("Order found", settings.Criteria.Single().Statement);
            AssertEqual(0, settings.Fields.Count);
        });

        failures += Run("Analysis publish checks name the missing setting", () =>
        {
            const string field = """{ "name": "City", "type": "text", "description": "Where they live" }""";
            (string Provider, string Model, string? Capability)[] enabled = [("OpenAI", "gpt-4o-mini", "Text")];
            string? Check(JsonObject config) => VoiceAgentAnalysisHelpers.Validate(config, enabled);

            AssertEqual(null, Check(Parse("""{ "__AnalysisCriteria__Voice": [{ "statement": "" }] }""")));
            AssertEqual(null, Check(AnalysisConfig()));
            AssertEqual(null, Check(AnalysisConfig(results: "[]", fields: $"[{field}]")));
            AssertContains("needs a model", Check(AnalysisConfig(model: "")));
            AssertContains("not enabled for this tenant", Check(AnalysisConfig(model: "gpt-other")));
            AssertContains("nothing to report", Check(AnalysisConfig(results: "[]")));
            AssertContains("needs a statement", Check(AnalysisConfig(criteria: """[{ "statement": " " }]""")));
            AssertContains("needs a statement", Check(AnalysisConfig(criteria: "[5]")));
            AssertContains("needs a description", Check(AnalysisConfig(fields: """[{ "name": "City", "type": "text" }]""")));
            AssertContains("needs a type", Check(AnalysisConfig(fields: """[{ "name": "City", "description": "x" }]""")));
            AssertContains("One of a list", Check(AnalysisConfig(
                fields: """[{ "name": "Topic", "type": "list", "description": "x", "options": ["Only"] }]""")));
            AssertContains("different name", Check(AnalysisConfig(fields: $"[{field}, {field}]")));
            AssertContains("up to 10", Check(AnalysisConfig(
                criteria: $"[{string.Join(',', Enumerable.Repeat("""{ "statement": "x" }""", 11))}]")));
        });

        failures += Run("A handover keeps the first agent's analysis", () =>
        {
            var primary = Create(Guid.NewGuid(), Guid.NewGuid(), "Support", AnalysisConfig());
            var manager = VoiceAgentSettingsFactory.CreateManager(Guid.NewGuid(), Guid.NewGuid(), "Billing", Parse("{}"));

            var effective = VoiceAgentSettingsFactory.CreateEffective(primary, manager);
            var snapshot = VoiceHistoryConfigMapper.FromSettings(effective);

            AssertEqual(true, effective.Analysis.Enabled);
            AssertEqual(true, snapshot.Analysis!.Enabled);
            AssertEqual("gpt-4o-mini", snapshot.Analysis.Model.Model);
        });

        failures += Run("Voice history snapshot keeps selected queues", () =>
        {
            var config = Parse("""
            {
                "__ToolsConfig__Voice": [
                    {
                        "tool": "queues",
                        "credential_name": "",
                        "queues": ["Sales", "Support"],
                        "actions": [{ "action": "get_queue", "approval": "auto" }]
                    }
                ]
            }
            """);
            var settings = Create(Guid.NewGuid(), Guid.NewGuid(), "Support", config);
            var snapshot = VoiceHistoryConfigMapper.FromSettings(settings);

            AssertEqual(1, snapshot.Tools.Count);
            AssertEqual("queues", snapshot.Tools[0].Tool);
            AssertEqual(2, snapshot.Tools[0].Queues.Count);
            AssertEqual("Sales", snapshot.Tools[0].Queues[0]);
            AssertEqual("Support", snapshot.Tools[0].Queues[1]);
        });

        failures += Run("Saved analysis is read from the session row and a stale one reads as failed", () =>
        {
            static JsonDocument Carrier(string analysis) => JsonDocument.Parse(
                $$"""{ "voice_history": { "internal": true, "kind": "session"{{analysis}} } }""");
            static JsonDocument Pending(int minutesAgo) => Carrier(
                $$""", "analysis": { "status": "pending", "startedAt": "{{DateTimeOffset.UtcNow.AddMinutes(-minutesAgo):O}}" }""");

            AssertEqual(null, VoiceHistoryConfigMapper.ReadAnalysis(Carrier("")));
            AssertEqual(null, VoiceHistoryConfigMapper.ReadAnalysis(null));
            AssertEqual("pending", VoiceHistoryConfigMapper.ReadAnalysis(Pending(1))!.Status);
            AssertEqual("failed", VoiceHistoryConfigMapper.ReadAnalysis(Pending(11))!.Status);

            var done = VoiceHistoryConfigMapper.ReadAnalysis(Carrier("""
                , "analysis": { "status": "completed", "startedAt": "2020-01-01T00:00:00+00:00", "intent": "Refund", "model": "gpt-5-mini",
                  "fields": [{ "name": "City", "value": null }], "inputTokens": 5 }
                """))!;
            AssertEqual("completed", done.Status);
            AssertEqual("Refund", done.Intent);
            AssertEqual("gpt-5-mini", done.Model);
            AssertEqual(null, done.Summary);
            AssertEqual(null, done.Fields.Single().Value);
        });

        Console.WriteLine($"\nVoice settings results: {(failures == 0 ? "ALL PASSED" : $"{failures} FAILED")}");
        return failures;
    }

    private static JsonObject AnalysisConfig(
        string model = "gpt-4o-mini",
        string? results = null,
        string criteria = "[]",
        string fields = "[]")
    {
        var config = Parse($$"""
            {
              "__AnalysisEnabled__Voice": true,
              "__ModelConfig__Analysis": { "provider": "openai", "model": "{{model}}", "credential_name": "" },
              "__AnalysisCriteria__Voice": {{criteria}},
              "__AnalysisFields__Voice": {{fields}}
            }
            """);
        if (results is not null)
            config["__AnalysisResults__Voice"] = JsonNode.Parse(results);
        return config;
    }

    private static JsonObject Parse(string json) => JsonNode.Parse(json)!.AsObject();

    private static string VoiceNodeFlowJson(string inputsJson) => $$"""
        {
          "nodes": [
            {
              "id": "voice",
              "type": "aiNode",
              "data": { "name": "CreateVoiceAIAgent", "inputs": [ {{inputsJson}} ] }
            }
          ],
          "edges": []
        }
        """;

    private static ReactFlowDataModel VoiceNodeFlow(string inputsJson) =>
        VoiceAgentGraphHelpers.TryParseFlow(VoiceNodeFlowJson(inputsJson))!;

    private static VoiceAgentSettingsDto Create(
        Guid flowVersionId,
        Guid flowId,
        string? agentName,
        JsonObject nodeConfig,
        string tenantContainer = "",
        string tenantSipDomain = "acme.sip.twilio.com") =>
        VoiceAgentSettingsFactory.Create(
            flowVersionId,
            flowId,
            agentName,
            nodeConfig,
            tenantContainer,
            tenantSipDomain);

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

    private static void AssertContains(string expected, string? actual)
    {
        if (actual is null || !actual.Contains(expected, StringComparison.Ordinal))
            throw new InvalidOperationException($"Expected a value containing '{expected}', got '{actual}'.");
    }
}
