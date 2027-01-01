using System.Text;
using System.Text.Json;
using AspNetToolkit.Enums;
using AspNetToolkit.Services;
using ExecutorLibrary.Models;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Logging.Abstractions;
using NodeLibrary.CloudConnectorNodes;
using NodeLibrary.Core;
using WorkspaceAPIs.Services;

namespace ExecutorLibrary.Tests.FlowProcessor;

/// <summary>
/// Regression harness for Text AI flow request shaping and tool resource references
/// in <see cref="ProcessLLMRequestNode"/>.
/// </summary>
public static class ProcessLLMRequestNodeHarness
{
    public static int Run()
    {
        var failures = 0;

        failures += Run("TextAiToolConfigForwardsNonEmptyArray", () =>
        {
            using var document = JsonDocument.Parse(
                """
                [
                  {
                    "tool": "translate",
                    "credential_name": "translation-credential",
                    "actions": [{ "action": "text", "approval": "auto" }]
                  }
                ]
                """);

            var payload = ProcessLLMRequestNode.BuildToolConfigPayload(document.RootElement);

            AssertTrue(payload is List<object> list && list.Count == 1,
                "a non-empty tools array must be forwarded as a list");
            using var serialized = JsonDocument.Parse(JsonSerializer.Serialize(payload));
            var tool = serialized.RootElement[0];
            AssertEqual("translate", tool.GetProperty("tool").GetString());
            AssertEqual("translation-credential", tool.GetProperty("credential_name").GetString());
            AssertEqual("auto", tool.GetProperty("actions")[0].GetProperty("approval").GetString());
        });

        failures += Run("TextAiToolConfigOmitsEmptyArray", () =>
        {
            using var document = JsonDocument.Parse("[]");

            AssertTrue(ProcessLLMRequestNode.BuildToolConfigPayload(document.RootElement) is null,
                "an empty tools array must be omitted from the request");
        });

        failures += Run("TextAiToolConfigOmitsLegacyObjectShape", () =>
        {
            using var document = JsonDocument.Parse("""{"tools":[{"name":"translate"}]}""");

            AssertTrue(ProcessLLMRequestNode.BuildToolConfigPayload(document.RootElement) is null,
                "an object tools config must be omitted instead of failing v2 request validation");
        });

        failures += Run("TextAiToolConfigOmitsUndefinedAndNull", () =>
        {
            using var document = JsonDocument.Parse("null");

            AssertTrue(ProcessLLMRequestNode.BuildToolConfigPayload(default) is null,
                "an unset JsonElement must be omitted");
            AssertTrue(ProcessLLMRequestNode.BuildToolConfigPayload(document.RootElement) is null,
                "a null tools config must be omitted");
        });

        failures += Run("TextAiToolRequestForwardsReasoningEffort", () =>
        {
            using var modelConfig = JsonDocument.Parse(
                """
                {
                  "provider": "openai",
                  "model": "o3-mini",
                  "max_output_tokens": 512,
                  "reasoning_effort": "high"
                }
                """);
            using var toolsConfig = JsonDocument.Parse("""[{"tool":"translate","actions":[]}]""");
            var payload = ProcessLLMRequestNode.BuildRequestPayload(
                modelConfig.RootElement,
                "hello",
                null,
                null,
                ProcessLLMRequestNode.BuildToolConfigPayload(toolsConfig.RootElement),
                Guid.Parse("11111111-1111-1111-1111-111111111111"),
                "Test Flow",
                null,
                null,
                null,
                null);

            using var serialized = JsonDocument.Parse(JsonSerializer.Serialize(payload));
            var root = serialized.RootElement;
            AssertEqual("high", root.GetProperty("reasoning_effort").GetString());
            AssertEqual("o3-mini", root.GetProperty("model").GetString());
            AssertEqual(512L, root.GetProperty("max_output_tokens").GetInt64());
        });

        failures += Run("TextAiRequestWithoutToolsOmitsReasoningEffort", () =>
        {
            using var modelConfig = JsonDocument.Parse(
                """
                {
                  "provider": "anthropic",
                  "model": "claude-sonnet-4-5-20250929",
                  "max_output_tokens": 512,
                  "reasoning_effort": "medium"
                }
                """);
            using var toolsConfig = JsonDocument.Parse("[]");
            var payload = ProcessLLMRequestNode.BuildRequestPayload(
                modelConfig.RootElement,
                "hello",
                null,
                null,
                ProcessLLMRequestNode.BuildToolConfigPayload(toolsConfig.RootElement),
                Guid.Parse("11111111-1111-1111-1111-111111111111"),
                "Test Flow",
                null,
                null,
                null,
                null);

            using var serialized = JsonDocument.Parse(JsonSerializer.Serialize(payload));
            var root = serialized.RootElement;
            AssertTrue(!root.TryGetProperty("reasoning_effort", out _),
                "a Text AI request without tools must omit reasoning_effort");
            AssertTrue(root.GetProperty("tool_config").ValueKind == JsonValueKind.Null,
                "an empty tools array must serialize as a null tool_config");
        });

        failures += Run("ChatAiRequestOmitsReasoningEffort", () =>
        {
            using var modelConfig = JsonDocument.Parse(
                """
                {
                  "provider": "openai",
                  "model": "gpt-4o-mini",
                  "max_output_tokens": 512,
                  "reasoning_effort": "medium"
                }
                """);
            using var toolsConfig = JsonDocument.Parse("[]");
            var payload = ProcessLLMRequestNode.BuildRequestPayload(
                modelConfig.RootElement,
                "hello",
                null,
                null,
                ProcessLLMRequestNode.BuildToolConfigPayload(toolsConfig.RootElement),
                Guid.Parse("11111111-1111-1111-1111-111111111111"),
                "Chat Flow",
                null,
                null,
                null,
                false);

            using var serialized = JsonDocument.Parse(JsonSerializer.Serialize(payload));
            var root = serialized.RootElement;
            AssertTrue(!root.TryGetProperty("reasoning_effort", out _),
                "Chat AI requests must omit the stored default reasoning_effort");
            AssertTrue(root.GetProperty("is_chat_agent").GetBoolean(),
                "Chat AI requests must stay marked as chat agent");
        });

        failures += Run("TextAiRequestForwardsSpaceAndEnvHeaders", () =>
        {
            var spaceId = Guid.Parse("22222222-2222-2222-2222-222222222222");
            using var request = ProcessLLMRequestNode.BuildHttpRequest(
                "http://localhost/llmpipeline/api/v2/llm/generate",
                """{"input":"hi"}""",
                new CallerContext
                {
                    AccessToken = "token",
                    EnvType = "prod",
                    SpaceId = spaceId,
                });

            AssertEqual(spaceId.ToString(), request.Headers.GetValues("X-Space-Id").Single());
            AssertEqual("prod", request.Headers.GetValues("X-Env-Type").Single());
            AssertEqual("Bearer", request.Headers.Authorization?.Scheme);
            AssertEqual("token", request.Headers.Authorization?.Parameter);
            AssertEqual("application/json", request.Content?.Headers.ContentType?.MediaType);

            using var centralRequest = ProcessLLMRequestNode.BuildHttpRequest(
                "http://localhost/llmpipeline/api/v2/llm/generate",
                """{"input":"hi"}""",
                new CallerContext { AccessToken = "token", SpaceId = Guid.Empty });
            AssertTrue(!centralRequest.Headers.Contains("X-Space-Id"),
                "Central flows must omit X-Space-Id");
        });

        failures += Run("FlowValidationCollectsNonCanonicalToolsConfigKeys", () =>
        {
            foreach (var key in new[] { "ToolsConfig", "toolsconfig", "TOOLSCONFIG" })
            {
                var references = ResourceFlowAccessHelpers.CollectReferencedResourceNames(
                    GraphWithToolInputs((key, "plain_tool", "plain_credential")));

                AssertTrue(references["tools"].Contains("plain_tool"),
                    $"flow validation must collect tool references from '{key}'");
                AssertTrue(references["credentials"].Contains("plain_credential"),
                    $"flow validation must collect credential references from '{key}'");
            }

            var duplicate = ResourceFlowAccessHelpers.CollectReferencedResourceNames(
                GraphWithToolInputs(
                    ("__ToolsConfig__Inferencing", "safe_tool", "safe_credential"),
                    ("ToolsConfig", "hidden_tool", "hidden_credential")));

            AssertTrue(duplicate["tools"].Contains("safe_tool") && duplicate["tools"].Contains("hidden_tool"),
                "duplicate canonical and plain ToolsConfig entries must both be collected");
            AssertTrue(
                duplicate["credentials"].Contains("safe_credential") &&
                duplicate["credentials"].Contains("hidden_credential"),
                "duplicate canonical and plain ToolsConfig credentials must both be collected");
        });

        failures += Run("FlowValidationCollectsStringEncodedToolsConfig", () =>
        {
            var encoded = ToolConfigJson("encoded_tool", "encoded_credential");
            foreach (var key in new[] { "ToolsConfig", "__ToolsConfig__Inferencing" })
            {
                var references = ResourceFlowAccessHelpers.CollectReferencedResourceNames(
                    GraphWithRawInputs((key, encoded)));

                AssertTrue(references["tools"].Contains("encoded_tool"),
                    $"flow validation must collect tool references from string-encoded '{key}'");
                AssertTrue(references["credentials"].Contains("encoded_credential"),
                    $"flow validation must collect credential references from string-encoded '{key}'");
            }

            var threw = false;
            try
            {
                ResourceFlowAccessHelpers.CollectReferencedResourceNames(
                    GraphWithRawInputs(("ToolsConfig", "{{dynamic_tools}}")));
            }
            catch (FlowValidationException)
            {
                threw = true;
            }
            AssertTrue(threw, "templated ToolsConfig values must fail flow validation closed");
        });

        failures += Run("FlowValidationSurfacesTemplatedToolsConfigMessage", () =>
        {
            const string expected =
                "Tools config 'ToolsConfig' cannot use dynamic template values during flow validation.";
            FlowValidationException? thrown = null;
            try
            {
                ResourceFlowAccessHelpers.CollectReferencedResourceNames(
                    GraphWithRawInputs(("ToolsConfig", "{{dynamic_tools}}")));
            }
            catch (FlowValidationException ex)
            {
                thrown = ex;
            }
            AssertTrue(thrown is not null, "templated ToolsConfig values must throw FlowValidationException");
            AssertEqual(expected, thrown!.Message);
            AssertEqual(expected, FlowBuilderService.GetPublishFailureDetail(thrown));

            var service = new ResourceFlowAccessService(
                null!,
                NullLogger<ResourceFlowAccessService>.Instance,
                new HttpContextAccessor(),
                null!,
                new FakeTenantService(),
                null!);
            var flowJson = JsonSerializer.Serialize(
                GraphWithRawInputs(("ToolsConfig", "{{dynamic_tools}}")));
            var response = service.ValidateRunResourceAccessAsync(
                Guid.NewGuid(),
                ConfigureEnvironmentType.Dev,
                null,
                Guid.NewGuid(),
                null,
                flowJson).GetAwaiter().GetResult();
            AssertEqual(400, response.StatusCode);
            AssertEqual(expected, response.Message);
        });

        failures += Run("FlowValidationIgnoresEmptyDuplicateToolsConfig", () =>
        {
            var realConfig = ToolConfigJson("restricted_tool", "restricted_credential");
            using var nullDocument = JsonDocument.Parse("null");
            foreach (var key in new[] { "__ToolsConfig__Inferencing", "ToolsConfig" })
            {
                foreach (var emptyValue in new object?[] { "", nullDocument.RootElement.Clone() })
                {
                    var references = ResourceFlowAccessHelpers.CollectReferencedResourceNames(
                        GraphWithRawInputs((key, realConfig), (key, emptyValue)));

                    AssertTrue(references["tools"].Contains("restricted_tool"),
                        $"empty duplicate '{key}' must not hide the applied tool reference");
                    AssertTrue(references["credentials"].Contains("restricted_credential"),
                        $"empty duplicate '{key}' must not hide the applied credential reference");
                }
            }
        });

        failures += Run("CustomToolCannotTakeQueueActionName", () =>
        {
            foreach (var operation in WorkspaceAPIs.Features.Tools.Helpers.QueuesToolHelpers.GetOperations())
            {
                using var schema = JsonDocument.Parse(
                    $$"""{"operations":[{"operationId":"queues_{{operation.OperationId}}"}]}""");
                AssertTrue(
                    WorkspaceAPIs.Features.Tools.Helpers.ToolOperationHelpers
                        .FindBuiltInActionCollision("Avintra", schema) is not null,
                    $"a custom action named like '{operation.OperationId}' must be refused");
            }
        });

        failures += Run("FlowValidationCollectsQueuesToolReferences", () =>
        {
            var encoded = JsonSerializer.Serialize(new[]
            {
                new Dictionary<string, object?>
                {
                    ["tool"] = "avintra_queues",
                    ["credential_name"] = "",
                    ["actions"] = new[]
                    {
                        new Dictionary<string, object?>
                        {
                            ["action"] = "get_queue",
                            ["approval"] = "auto",
                        },
                    },
                },
            });
            foreach (var key in new[] { "__ToolsConfig__Voice", "ToolsConfig" })
            {
                var graph = GraphWithRawInputs((key, encoded));
                var references = ResourceFlowAccessHelpers.CollectReferencedResourceNames(graph);

                AssertTrue(
                    ResourceFlowAccessHelpers.UsesQueuesTool(graph),
                    $"publishing must detect the built-in Avintra Queues tool in '{key}'");
                var actions = ResourceFlowAccessHelpers.GetQueuesToolActions(graph);
                AssertTrue(
                    actions.Count == 1 && actions.Contains("get_queue"),
                    $"only the saved queue actions may be granted from '{key}'");
                AssertTrue(
                    references["tools"].Count == 0,
                    $"built-in Queues tool must not be collected as a custom tool from '{key}'");
                AssertTrue(
                    references["credentials"].Count == 0,
                    $"built-in Queues tool must not collect credentials from '{key}'");
            }

            var legacyCustom = JsonSerializer.Serialize(new[]
            {
                new Dictionary<string, object?>
                {
                    ["tool"] = "queues",
                    ["credential_name"] = "legacy_queue_credential",
                    ["actions"] = new[]
                    {
                        new Dictionary<string, object?>
                        {
                            ["action"] = "get_ticket",
                            ["approval"] = "auto",
                        },
                    },
                },
            });
            var legacyReferences = ResourceFlowAccessHelpers.CollectReferencedResourceNames(
                GraphWithRawInputs(("ToolsConfig", legacyCustom)));

            AssertTrue(
                legacyReferences["tools"].Contains("queues"),
                "a custom tool named queues must stay a custom tool");
            AssertTrue(
                legacyReferences["credentials"].Contains("legacy_queue_credential"),
                "a custom tool named queues must keep collecting its credential");
            AssertTrue(
                !ResourceFlowAccessHelpers.UsesQueuesTool(GraphWithRawInputs(("ToolsConfig", legacyCustom))),
                "a custom tool named queues must not be treated as the built-in tool");
        });

        failures += Run("QueueToolHeaderAllowlistFailsClosed", () =>
        {
            var context = new DefaultHttpContext();
            AssertTrue(
                QueueAccessHelpers.GetToolAllowedQueueIds(context) is null,
                "a request outside the tool endpoints must not be limited to agent queues");
            AssertTrue(
                QueueAccessHelpers.GetToolAllowedActions(context) is null,
                "missing action header must be reported as absent");

            context.Request.Headers[QueueAccessHelpers.ToolActionsHeaderName] =
                Convert.ToBase64String(Encoding.UTF8.GetBytes("""["update_work_item","get_work_item_by_id"]"""));
            var actions = QueueAccessHelpers.GetToolAllowedActions(context);
            AssertTrue(
                actions is not null &&
                actions.Contains("UPDATE_WORK_ITEM") &&
                actions.Contains("get_work_item_by_id"),
                "action header must compare actions case-insensitively");

            context.Request.Headers[QueueAccessHelpers.ToolActionsHeaderName] = "not-base64";
            var malformedActions = QueueAccessHelpers.GetToolAllowedActions(context);
            AssertTrue(
                malformedActions is not null && malformedActions.Count == 0,
                "malformed action header must fail closed with an empty allowlist");
        });

        failures += Run("AgentRiskRegistryExtractsStringEncodedTools", () =>
        {
            var encoded = ToolConfigJson("encoded_tool", "encoded_credential");
            var flowJson = JsonSerializer.Serialize(new
            {
                nodes = new[]
                {
                    new
                    {
                        id = "ai-1",
                        type = "aiNode",
                        data = new
                        {
                            name = "CreateInferencingAIAgent",
                            inputs = new object[]
                            {
                                new
                                {
                                    key = "__ModelConfig__Inferencing",
                                    value = new { provider = "openai", model = "gpt-4o-mini" },
                                },
                                new { key = "__ToolsConfig__Inferencing", value = encoded },
                                new { key = "__ToolsConfig__Inferencing", value = "" },
                                new { key = "ToolsConfig", value = encoded },
                            },
                        },
                    },
                },
                edges = Array.Empty<object>(),
            });

            var (_, tools, _, _) = AgentRiskRegistryService.ResolveDependencies(flowJson);

            AssertTrue(tools.Count == 2, "risk registry must extract tools from both string-encoded keys");
            AssertTrue(
                tools.All(tool => tool.Tool == "encoded_tool" && tool.CredentialName == "encoded_credential"),
                "risk registry tool rows must include string-decoded tool and credential names");
        });

        return failures;
    }

    private static string ToolConfigJson(string tool, string credential)
        => JsonSerializer.Serialize(new[]
        {
            new Dictionary<string, object?>
            {
                ["tool"] = tool,
                ["credential_name"] = credential,
                ["actions"] = new List<Dictionary<string, object?>>
                {
                    new() { ["action"] = "text", ["approval"] = "auto" },
                },
            },
        });

    private static ReactFlowDataModel GraphWithRawInputs(
        params (string Key, object? Value)[] inputs)
    {
        return new ReactFlowDataModel
        {
            Nodes =
            [
                new ReactFlowNodeModel
                {
                    Data = new ReactFlowNodeData
                    {
                        Inputs = inputs.Select(input => new ReactFlowNodeInput
                        {
                            Key = input.Key,
                            Value = input.Value,
                        }).ToList(),
                    },
                },
            ],
        };
    }

    private static ReactFlowDataModel GraphWithToolInputs(
        params (string Key, string Tool, string Credential)[] inputs)
    {
        return new ReactFlowDataModel
        {
            Nodes =
            [
                new ReactFlowNodeModel
                {
                    Data = new ReactFlowNodeData
                    {
                        Inputs = inputs.Select(input => new ReactFlowNodeInput
                        {
                            Key = input.Key,
                            Value = new List<Dictionary<string, object?>>
                            {
                                new()
                                {
                                    ["tool"] = input.Tool,
                                    ["credential_name"] = input.Credential,
                                    ["actions"] = new List<Dictionary<string, object?>>
                                    {
                                        new() { ["action"] = "text", ["approval"] = "auto" },
                                    },
                                },
                            },
                        }).ToList(),
                    },
                },
            ],
        };
    }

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

    private sealed class FakeTenantService : ICurrentTenantService
    {
        public Guid CurrentTenantId { get; set; }
        public Guid CurrentUserId { get; set; }
        public Guid CurrentSpaceId { get; set; }
        public ConfigureEnvironmentType CurrentEnvType { get; set; } = ConfigureEnvironmentType.Dev;
        public string CurrentTenantContainerName => "test";
        public Task<string> SetTenantAndUser(string tenantId, string userId) => Task.FromResult("pass");
    }

    private static void AssertEqual(object? expected, object? actual)
    {
        if (!Equals(expected, actual))
            throw new InvalidOperationException($"Expected '{expected}', got '{actual}'.");
    }

    private static void AssertTrue(bool condition, string message)
    {
        if (!condition)
            throw new InvalidOperationException(message);
    }
}
