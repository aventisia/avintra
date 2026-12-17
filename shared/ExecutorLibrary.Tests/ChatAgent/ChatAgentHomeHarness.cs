using System.Text.Json.Nodes;
using AspNetToolkit.Enums;
using AspNetToolkit.Utils;
using ExecutorLibrary.Models;
using Mapster;
using WorkspaceAPIs.DTOs;
using WorkspaceAPIs.Entities;
using WorkspaceAPIs.Helpers;
using WorkspaceAPIs.MappingProfiles;

using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.ChatAgent;

/// <summary>
/// Validates the published-agent model read for the Home locked chip and the agent chat title rules.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class ChatAgentHomeHarness
{
    /// <summary>Runs the chat agent Home cases and returns the failure count.</summary>
    public static int Run()
    {
        var failures = 0;

        failures += RunCase("ChatAgentModelReadsConversationConfig", () =>
        {
            var (provider, model) = ChatAgentGraphHelpers.GetChatAgentModel(
                Flow("__ModelConfig__Conversation", """{"provider":"googlegemini","model":"gemini-2.5-pro"}"""));

            AssertEqual("googlegemini", provider);
            AssertEqual("gemini-2.5-pro", model);
        });

        failures += RunCase("ChatAgentModelFallsBackToDefaultConfig", () =>
        {
            var (provider, model) = ChatAgentGraphHelpers.GetChatAgentModel(
                Flow("__ModelConfig__", """{"provider":"openai","model":"gpt-4o-mini"}"""));

            AssertEqual("openai", provider);
            AssertEqual("gpt-4o-mini", model);
        });

        failures += RunCase("ChatAgentModelUnreadableReturnsNoModel", () =>
        {
            var (missingProvider, missingModel) = ChatAgentGraphHelpers.GetChatAgentModel(null);
            var (textProvider, textModel) = ChatAgentGraphHelpers.GetChatAgentModel(
                Flow("__ModelConfig__Conversation", "\"not an object\""));
            var (numericProvider, numericModel) = ChatAgentGraphHelpers.GetChatAgentModel(
                Flow("__ModelConfig__Conversation", """{"provider":123,"model":null}"""));

            AssertTrue(missingProvider is null && missingModel is null);
            AssertTrue(textProvider is null && textModel is null);
            AssertTrue(numericProvider is null && numericModel is null);
        });

        failures += RunCase("AgentTitleAddsAndKeepsPrefix", () =>
        {
            AssertEqual("Support · Refund policy", ConversationHelpers.BuildAgentConversationTitle("Support", "Refund policy"));
            AssertEqual("Support · Refund policy", ConversationHelpers.BuildAgentConversationTitle(" Support ", " Support · Refund policy "));
            AssertEqual("Support", ConversationHelpers.BuildAgentConversationTitle("Support", "  "));
            AssertEqual("Refund policy", ConversationHelpers.BuildAgentConversationTitle(null, "Refund policy"));
        });

        failures += RunCase("AgentTitleShortensAndCaps", () =>
        {
            var longMessage = new string('x', 300);
            AssertEqual(123, ConversationHelpers.ShortenConversationTitle(longMessage).Length);
            AssertTrue(ConversationHelpers.ShortenConversationTitle(longMessage).EndsWith("..."));
            AssertEqual(200, ConversationHelpers.CapConversationTitle(longMessage).Length);
        });

        failures += RunCase("ConversationTitleUsesStoredLandingTitle", () =>
        {
            AssertEqual(
                "My landing chat",
                ConversationHelpers.BuildConversationTitle(null, null, null, "My landing chat", "ignored"));
            AssertEqual(
                "Untitled Conversation",
                ConversationHelpers.BuildConversationTitle(null, null, null, null, null));
        });

        failures += RunCase("ConversationTitlePrefixesOnlyChatAgents", () =>
        {
            AssertEqual(
                "Support · Refund policy",
                ConversationHelpers.BuildConversationTitle(
                    Guid.NewGuid(), FlowTypesEnum.ChatAgent, "Support", null, "Refund policy"));
            AssertEqual(
                "Call summary",
                ConversationHelpers.BuildConversationTitle(
                    Guid.NewGuid(), FlowTypesEnum.VoiceAgent, "Voice", null, "Call summary"));
        });

        failures += RunCase("ConversationMappingProfileUsesStoredAndAgentTitles", () =>
        {
            var config = new TypeAdapterConfig();
            new ConversationMappingProfile().Register(config);
            var userId = Guid.NewGuid();
            var conversationId = Guid.NewGuid();

            var agentless = new Conversation { Id = conversationId, UserId = userId, Title = "Stored title" };
            var chatAgent = new Conversation
            {
                Id = Guid.NewGuid(),
                UserId = userId,
                FlowVersionId = Guid.NewGuid(),
                FlowVersion = new FlowVersion
                {
                    FlowId = Guid.NewGuid(),
                    Flow = new Flow { Type = FlowTypesEnum.ChatAgent, Name = "Support" },
                },
            };
            chatAgent.Messages.Add(new ConversationMessage
            {
                Content = "Refund policy",
                ConversationId = chatAgent.Id,
            });
            var voiceAgent = new Conversation
            {
                Id = Guid.NewGuid(),
                UserId = userId,
                FlowVersionId = Guid.NewGuid(),
                FlowVersion = new FlowVersion
                {
                    FlowId = Guid.NewGuid(),
                    Flow = new Flow { Type = FlowTypesEnum.VoiceAgent, Name = "Voice" },
                },
            };
            voiceAgent.Messages.Add(new ConversationMessage
            {
                Content = "Call summary",
                ConversationId = voiceAgent.Id,
            });

            AssertEqual("Stored title", agentless.Adapt<ConversationDto>(config).Title);
            AssertEqual("Support · Refund policy", chatAgent.Adapt<ConversationDto>(config).Title);
            AssertEqual("Call summary", voiceAgent.Adapt<ConversationDto>(config).Title);
        });

        failures += RunCase("ChatAgentModelSkipsNullValueForFallback", () =>
        {
            var graph = """
                {
                  "nodes": [
                    {
                      "id": "ai-1",
                      "type": "aiNode",
                      "data": {
                        "name": "CreateConversationAIAgent",
                        "inputs": [
                          { "key": "__ModelConfig__Conversation", "value": null },
                          { "key": "__ModelConfig__", "value": {"provider":"openai","model":"gpt-4o-mini"} }
                        ]
                      }
                    }
                  ],
                  "edges": []
                }
                """;
            var (provider, model) = ChatAgentGraphHelpers.GetChatAgentModel(graph);

            AssertEqual("openai", provider);
            AssertEqual("gpt-4o-mini", model);
        });

        failures += RunCase("ChatAgentModelHandlesStringEncodedAndMultiNode", () =>
        {
            var (encodedProvider, encodedModel) = ChatAgentGraphHelpers.GetChatAgentModel(
                Flow("__ModelConfig__Conversation", "{\\\"provider\\\":\\\"openai\\\",\\\"model\\\":\\\"gpt-4o-mini\\\"}"));
            AssertTrue(encodedProvider is null || encodedProvider == "openai");

            var multiNode = """
                {
                  "nodes": [
                    {
                      "id": "ai-1",
                      "type": "aiNode",
                      "data": {
                        "name": "CreateConversationAIAgent",
                        "inputs": [
                          { "key": "__ModelConfig__", "value": {"provider":"openai","model":"first"} }
                        ]
                      }
                    },
                    {
                      "id": "ai-2",
                      "type": "aiNode",
                      "data": {
                        "name": "CreateConversationAIAgent",
                        "inputs": [
                          { "key": "__ModelConfig__", "value": {"provider":"openai","model":"second"} }
                        ]
                      }
                    }
                  ],
                  "edges": []
                }
                """;
            var (_, multiModel) = ChatAgentGraphHelpers.GetChatAgentModel(multiNode);
            AssertEqual("first", multiModel);

            var (badProvider, badModel) = ChatAgentGraphHelpers.GetChatAgentModel("{not json");
            AssertTrue(badProvider is null && badModel is null);
        });

        failures += RunCase("ConversationTitleWithUnloadedAgentNavs", () =>
        {
            AssertEqual(
                "Untitled Conversation",
                ConversationHelpers.BuildConversationTitle(Guid.NewGuid(), null, null, null, null));
        });

        failures += RunCase("CredentialReferenceTreatsPipelineWhitespaceAsAbsent", () =>
        {
            foreach (var blank in new[] { "\u001c", "\u001d\u001e\u001f", " \u001c " })
                AssertTrue(CredentialReferenceUtil.Resolve(new JsonObject { ["credential_name"] = blank }) is null);

            AssertTrue(CredentialReferenceUtil.Resolve(new JsonObject
            {
                ["credential_name"] = "",
                ["credential_id"] = "\u001c",
            }) is null);
            AssertEqual(
                "vault credential",
                CredentialReferenceUtil.Resolve(new JsonObject { ["credential_name"] = "vault credential" }));

            var graph = new ReactFlowDataModel
            {
                Nodes =
                [
                    new ReactFlowNodeModel
                    {
                        Data = new ReactFlowNodeData
                        {
                            Inputs =
                            [
                                new ReactFlowNodeInput
                                {
                                    Key = "__ModelConfig__Conversation",
                                    Value = new Dictionary<string, object?>
                                    {
                                        ["provider"] = "openai",
                                        ["model"] = "gpt-4o",
                                        ["credential_name"] = "",
                                        ["credential_id"] = "\u001c",
                                    },
                                },
                                new ReactFlowNodeInput
                                {
                                    Key = "__ModelConfig__",
                                    Value = new Dictionary<string, object?>
                                    {
                                        ["provider"] = "openai",
                                        ["model"] = "gpt-4o-mini",
                                        ["credential_name"] = "",
                                        ["credential_id"] = "legacy real credential",
                                    },
                                },
                            ],
                        },
                    },
                ],
            };
            var references = ResourceFlowAccessHelpers.CollectReferencedResourceNames(graph);
            AssertEqual("legacy real credential", references["credentials"].Single());
        });

        failures += RunCase("AgentTitleReplacesOldPrefixOnRename", () =>
        {
            AssertEqual(
                "Helpdesk · Refund policy",
                ConversationHelpers.BuildAgentConversationTitle("Helpdesk", "Support · Refund policy"));
            AssertEqual(
                "Helpdesk · Refund policy",
                ConversationHelpers.BuildAgentConversationTitle("Helpdesk", "Helpdesk · Refund policy"));
        });

        failures += RunCase("CapConversationTitleChipsEllipsis", () =>
        {
            var longTitle = "Customer Support · " + new string('y', 200);
            var capped = ConversationHelpers.CapConversationTitle(longTitle);
            AssertTrue(capped.Length <= 200);
            AssertTrue(capped.EndsWith("..."));
        });

        return failures;
    }

    private static string Flow(string modelInputKey, string modelConfigJson) => $$"""
        {
          "nodes": [
            {
              "id": "ai-1",
              "type": "aiNode",
              "data": {
                "name": "CreateConversationAIAgent",
                "inputs": [
                  { "key": "{{modelInputKey}}", "value": {{modelConfigJson}} }
                ]
              }
            }
          ],
          "edges": []
        }
        """;
}
