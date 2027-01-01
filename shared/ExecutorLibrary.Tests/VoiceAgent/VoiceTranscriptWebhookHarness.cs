using System.IdentityModel.Tokens.Jwt;
using System.Linq.Expressions;
using System.Net;
using System.Reflection;
using System.Security.Claims;
using System.Text;
using System.Text.Json;
using AspNetToolkit.Config;
using AspNetToolkit.Enums;
using AspNetToolkit.Services;
using Microsoft.AspNetCore.Http;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Query;
using Microsoft.Extensions.Logging.Abstractions;
using WorkspaceAPIs.DTOs;
using WorkspaceAPIs.Entities;
using WorkspaceAPIs.Enums;
using WorkspaceAPIs.Features.VoiceSessions;
using WorkspaceAPIs.Features.VoiceSessions.Service;
using WorkspaceAPIs.Helpers;
using WorkspaceAPIs.Repos;
using WorkspaceAPIs.Services;
using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.VoiceAgent;

/// <summary>
/// Validates pure transcript webhook helpers and resource credential collection.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class VoiceTranscriptWebhookHarness
{
    public static int Run()
    {
        var failures = 0;
        const string fullUrl = "https://hooks.example.com:8443/private/path?token=super-secret";

        failures += RunCase("W1 mode normalization and env mapping follow call mode", () =>
        {
            AssertEqual("live", VoiceTranscriptWebhookHelpers.NormalizeMode(null));
            AssertEqual("live", VoiceTranscriptWebhookHelpers.NormalizeMode("other"));
            AssertEqual("live", VoiceTranscriptWebhookHelpers.NormalizeMode(" LIVE "));
            AssertEqual("test", VoiceTranscriptWebhookHelpers.NormalizeMode(" TEST "));
            AssertEqual(ConfigureEnvironmentType.Prod, VoiceTranscriptWebhookHelpers.ResolveEnvType("live"));
            AssertEqual(ConfigureEnvironmentType.Dev, VoiceTranscriptWebhookHelpers.ResolveEnvType("test"));
            AssertEqual(ConfigureEnvironmentType.Prod, VoiceTranscriptWebhookHelpers.ResolveEnvType("unknown"));
        });

        failures += RunCase("W2 target host exposes only the host and rejects invalid URLs", () =>
        {
            AssertEqual("hooks.example.com", VoiceTranscriptWebhookHelpers.GetTargetHost(fullUrl));
            AssertEqual("example.com", VoiceTranscriptWebhookHelpers.GetTargetHost("https://user:pass@example.com/secret?x=1"));
            AssertTrue(VoiceTranscriptWebhookHelpers.GetTargetHost(null) is null);
            AssertTrue(VoiceTranscriptWebhookHelpers.GetTargetHost("   ") is null);
            AssertTrue(VoiceTranscriptWebhookHelpers.GetTargetHost("not a url") is null);
            AssertTrue(VoiceTranscriptWebhookHelpers.GetTargetHost("ftp://example.com/hook") is null);
            AssertTrue(VoiceTranscriptWebhookHelpers.GetTargetHost("javascript:alert(1)") is null);
        });

        failures += RunCase("W3 resource references ignore the optional plain-text webhook secret", () =>
        {
            const string withPlaintext = """
            {
              "nodes": [
                {
                  "id": "voice",
                  "type": "aiNode",
                  "data": {
                    "name": "CreateVoiceAIAgent",
                    "inputs": [
                      { "key": "__TranscriptWebhookSecret__Voice", "value": "plain-secret" }
                    ]
                  }
                }
              ],
              "edges": []
            }
            """;

            var plaintextRefs = ResourceFlowAccessHelpers.CollectReferencedResourceNames(
                VoiceAgentGraphHelpers.TryParseFlow(withPlaintext)!);
            AssertTrue(plaintextRefs["credentials"].Count == 0);
        });

        failures += RunCase("W4 payload carries optional secret, agent identity, mode, and stable idempotency key", () =>
        {
            var conversationId = Guid.Parse("11111111-1111-1111-1111-111111111111");
            var flowId = Guid.Parse("22222222-2222-2222-2222-222222222222");
            var versionId = Guid.Parse("33333333-3333-3333-3333-333333333333");
            var endedAt = new DateTimeOffset(2026, 1, 2, 3, 4, 5, TimeSpan.Zero);

            using var signedDocument = JsonDocument.Parse(
                VoiceTranscriptWebhookHelpers.BuildLlmPipelinePayloadJson(
                    "https://example.com/hook",
                    "  secret key  ",
                    endedAt,
                    flowId,
                    "Support Agent",
                    versionId,
                    "test",
                    conversationId));
            var signedRoot = signedDocument.RootElement;
            AssertEqual("  secret key  ", signedRoot.GetProperty("webhook_secret").GetString());
            AssertEqual("test", signedRoot.GetProperty("mode").GetString());
            AssertEqual($"voice-transcript-{conversationId}", signedRoot.GetProperty("idempotency_key").GetString());
            AssertEqual(endedAt.UtcDateTime.ToString("O"), signedRoot.GetProperty("ended_at").GetString());
            AssertEqual(flowId, signedRoot.GetProperty("agent_identity").GetProperty("id").GetGuid());
            AssertEqual("Support Agent", signedRoot.GetProperty("agent_identity").GetProperty("name").GetString());
            AssertEqual(versionId, signedRoot.GetProperty("agent_identity").GetProperty("versionId").GetGuid());
            AssertTrue(!signedRoot.TryGetProperty("redaction", out _));

            using var unsignedDocument = JsonDocument.Parse(
                VoiceTranscriptWebhookHelpers.BuildLlmPipelinePayloadJson(
                    "https://example.com/hook",
                    null,
                    endedAt,
                    flowId,
                    "Support Agent",
                    versionId,
                    "live",
                    conversationId));
            AssertEqual(JsonValueKind.Null, unsignedDocument.RootElement.GetProperty("webhook_secret").ValueKind);
            AssertEqual("live", unsignedDocument.RootElement.GetProperty("mode").GetString());
        });

        failures += RunCase("W5 request headers derive environment, space, and worker claim from trusted values", () =>
        {
            var spaceId = Guid.Parse("44444444-4444-4444-4444-444444444444");
            var conversationId = Guid.Parse("55555555-5555-5555-5555-555555555555");

            AssertEqual("dev", VoiceTranscriptWebhookHelpers.GetEnvironmentHeaderValue("test"));
            AssertEqual("prod", VoiceTranscriptWebhookHelpers.GetEnvironmentHeaderValue("live"));
            AssertEqual("prod", VoiceTranscriptWebhookHelpers.GetEnvironmentHeaderValue(null));
            AssertEqual(null, VoiceTranscriptWebhookHelpers.GetSpaceHeaderValue(null));
            AssertEqual(null, VoiceTranscriptWebhookHelpers.GetSpaceHeaderValue(Guid.Empty));
            AssertEqual(spaceId.ToString(), VoiceTranscriptWebhookHelpers.GetSpaceHeaderValue(spaceId));
            AssertEqual(true, VoiceTranscriptWebhookHelpers.IsWorkerConversationClaimValid(conversationId.ToString(), conversationId));
            AssertEqual(false, VoiceTranscriptWebhookHelpers.IsWorkerConversationClaimValid(Guid.NewGuid().ToString(), conversationId));
            AssertEqual(false, VoiceTranscriptWebhookHelpers.IsWorkerConversationClaimValid("not-a-guid", conversationId));
            AssertEqual(false, VoiceTranscriptWebhookHelpers.IsWorkerConversationClaimValid(null, conversationId));
        });

        failures += RunCase("W6 redacting a transcript webhook secret keeps the rest of the graph", () =>
        {
            const string signedFlow = """
                {
                  "nodes": [
                    {
                      "id": "voice",
                      "type": "aiNode",
                      "data": {
                        "name": "CreateVoiceAIAgent",
                        "inputs": [
                          { "key": "__TranscriptWebhookEnabled__Voice", "value": true },
                          { "key": "__TranscriptWebhookUrl__Voice", "value": "https://example.com/hook" },
                          { "key": "__TranscriptWebhookSecret__Voice", "value": "  plain-secret  " }
                        ]
                      }
                    }
                  ],
                  "edges": []
                }
                """;
            const string legacyCredentialFlow = """
                {
                  "nodes": [
                    {
                      "id": "voice",
                      "type": "aiNode",
                      "data": {
                        "name": "CreateVoiceAIAgent",
                        "inputs": [
                          { "key": "__TranscriptWebhookSecret__Voice", "value": { "credential_name": "Billing signer" } }
                        ]
                      }
                    }
                  ],
                  "edges": []
                }
                """;
            const string unsignedFlow = """
                {
                  "nodes": [
                    {
                      "id": "voice",
                      "type": "aiNode",
                      "data": {
                        "name": "CreateVoiceAIAgent",
                        "inputs": [
                          { "key": "__TranscriptWebhookEnabled__Voice", "value": false }
                        ]
                      }
                    }
                  ],
                  "edges": []
                }
                """;

            var redacted = VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(signedFlow)!;
            AssertTrue(redacted != signedFlow);
            AssertEqual(null, VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(redacted));
            AssertEqual("https://example.com/hook", VoiceAgentGraphHelpers.GetTranscriptWebhookUrl(redacted));
            AssertEqual(true, VoiceAgentGraphHelpers.IsTranscriptWebhookEnabled(redacted));

            var redactedLegacy = VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(legacyCredentialFlow)!;
            AssertEqual(null, VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(redactedLegacy));
            AssertEqual(false, VoiceAgentGraphHelpers.HasUnsupportedTranscriptWebhookSecret(redactedLegacy));

            const string pascalCaseFlow = """
                {
                  "Nodes": [
                    {
                      "Type": "aiNode",
                      "Data": {
                        "Name": "CreateVoiceAIAgent",
                        "Inputs": [
                          { "Key": "__TranscriptWebhookSecret__Voice", "Value": "pascal-secret-12345" }
                        ]
                      }
                    }
                  ],
                  "Edges": []
                }
                """;
            var redactedPascal = VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(pascalCaseFlow)!;
            AssertEqual(null, VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(redactedPascal));
            AssertEqual(
                null,
                VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(
                    VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(pascalCaseFlow)));

            const string malformedShapeFlow = """
                {
                  "nodes": [
                    { "type": 42, "data": "not-an-object" },
                    { "type": "aiNode", "data": { "name": "CreateVoiceAIAgent", "inputs": [{ "key": 7, "value": "x" }] } }
                  ]
                }
                """;
            AssertEqual(
                malformedShapeFlow,
                VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(malformedShapeFlow));

            AssertEqual(unsignedFlow, VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(unsignedFlow));
            AssertEqual("not-json", VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret("not-json"));
            AssertEqual(null, VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(null));
        });

        failures += RunCase("W7 request building stays bounded and safe", () =>
        {
            var conversationId = Guid.Parse("66666666-6666-6666-6666-666666666666");
            var spaceId = Guid.Parse("77777777-7777-7777-7777-777777777777");
            var endpoint = VoiceTranscriptWebhookHelpers.BuildWebhookEndpoint(
                "https://pipeline.test",
                conversationId);
            AssertEqual(
                $"https://pipeline.test/api/chat/conversations/{conversationId}/transcript-webhook",
                endpoint);

            using (var request = VoiceTranscriptWebhookHelpers.BuildWebhookRequest(
                endpoint,
                """{"webhook_url":"https://example.com/hook"}""",
                "jwt-token",
                "test",
                spaceId))
            {
                AssertEqual(HttpMethod.Post, request.Method);
                AssertEqual(endpoint, request.RequestUri!.ToString());
                AssertEqual("Bearer", request.Headers.Authorization?.Scheme);
                AssertEqual("jwt-token", request.Headers.Authorization?.Parameter);
                AssertEqual("dev", request.Headers.GetValues("X-Env-Type").Single());
                AssertEqual(spaceId.ToString(), request.Headers.GetValues("X-Space-Id").Single());
                AssertEqual("application/json", request.Content?.Headers.ContentType?.MediaType);
                AssertEqual("utf-8", request.Content?.Headers.ContentType?.CharSet);
                AssertEqual(
                    """{"webhook_url":"https://example.com/hook"}""",
                    request.Content!.ReadAsStringAsync().GetAwaiter().GetResult());
            }

            using (var liveRequest = VoiceTranscriptWebhookHelpers.BuildWebhookRequest(
                endpoint,
                "{}",
                "jwt-token",
                "live",
                null))
            {
                AssertEqual("prod", liveRequest.Headers.GetValues("X-Env-Type").Single());
                AssertTrue(!liveRequest.Headers.Contains("X-Space-Id"));
            }
        });

        failures += RunCase("W8 dispatcher scopes ownership and skips ineligible flows", () =>
            RunDispatcherScopingAndSkipCases().GetAwaiter().GetResult());

        failures += RunCase("W9 dispatcher sends one request with recorded test mode and metadata", () =>
            RunDispatcherDeliveryCase().GetAwaiter().GetResult());

        failures += RunCase("W10 dispatcher swallows hand-off failures without resending", () =>
            RunDispatcherFailureCases().GetAwaiter().GetResult());

        failures += RunCase("W11 flow load redacts the signing secret unless the caller can edit", () =>
            RunFlowLoadRedactionCase().GetAwaiter().GetResult());

        failures += RunCase("W12 version history detail and clone redact the secret unless the caller can edit", () =>
            RunVersionHistoryRedactionCase().GetAwaiter().GetResult());

        Console.WriteLine($"\nVoice transcript webhook results: {(failures == 0 ? "ALL PASSED" : $"{failures} FAILED")}");
        return failures;
    }

    private static async Task RunFlowLoadRedactionCase()
    {
        var creatorId = Guid.NewGuid();
        var viewerId = Guid.NewGuid();
        var tenantId = Guid.NewGuid();
        var flowId = Guid.NewGuid();
        var versionId = Guid.NewGuid();
        var graph = WebhookGraph(
            true,
            "https://hooks.example.com/transcript?token=abc",
            "plain-transcript-secret-1234");
        var flow = new Flow
        {
            Id = flowId,
            TenantId = tenantId,
            Type = FlowTypesEnum.VoiceAgent,
            Name = "Support Agent",
            CreatedByUserId = creatorId,
        };
        var version = new FlowVersion
        {
            Id = versionId,
            TenantId = tenantId,
            FlowId = flowId,
            Flow = flow,
            IsPublished = true,
            VersionNumber = 3,
            ReactFlowObject = graph,
        };

        async Task<LoadFlowDto> LoadAs(Guid callerId, ResourceAccessTypeEnum? accessLevel)
        {
            var flowRepo = CreateProxy<IFlowRepo>((method, args) => method.Name switch
            {
                "GetByConditionAsync" => QueryInMemory(
                    new[] { flow },
                    (Expression<Func<Flow, bool>>)args![0]!),
                _ => throw new NotSupportedException(method.Name),
            });
            var flowVersionRepo = CreateProxy<IFlowVersionRepo>((method, args) => method.Name switch
            {
                "GetByConditionAsync" => QueryInMemory(
                    new[] { version },
                    (Expression<Func<FlowVersion, bool>>)args![0]!),
                _ => throw new NotSupportedException(method.Name),
            });
            var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
            {
                "get_FlowRepo" => flowRepo,
                "get_FlowVersionRepo" => flowVersionRepo,
                _ => throw new NotSupportedException(method.Name),
            });
            var accessService = CreateProxy<IResourceUserAccessService>((method, _) => method.Name switch
            {
                "GetResourceAccessAsync" => Task.FromResult<(bool HasAccess, ResourceAccessTypeEnum? AccessLevel)>(
                    (true, accessLevel)),
                _ => throw new NotSupportedException(method.Name),
            });
            var guardService = CreateProxy<IUserManagementGuardService>((method, _) => method.Name switch
            {
                "HasRole" => true,
                _ => throw new NotSupportedException(method.Name),
            });
            var httpContextAccessor = new HttpContextAccessor
            {
                HttpContext = new DefaultHttpContext
                {
                    User = new ClaimsPrincipal(new ClaimsIdentity(
                        new[] { new Claim("uid", callerId.ToString()) },
                        "Test")),
                },
            };
            var service = new FlowBuilderService(
                NullLogger<FlowBuilderService>.Instance,
                unitOfWork,
                httpContextAccessor,
                guardService,
                null!,
                accessService,
                null!,
                null!,
                null!,
                null!,
                null!,
                null!,
                null!,
                null!,
                null!);

            var response = await service.GetFlowToLoadAsync(flowId, null);
            AssertEqual(200, response.StatusCode, response.Message);
            return response.Data!;
        }

        var viewLoad = await LoadAs(viewerId, ResourceAccessTypeEnum.View);
        AssertEqual(ResourceAccessTypeEnum.View, viewLoad.AccessLevel);
        AssertEqual(null, VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(viewLoad.ReactFlowObject));
        AssertEqual(
            "https://hooks.example.com/transcript?token=abc",
            VoiceAgentGraphHelpers.GetTranscriptWebhookUrl(viewLoad.ReactFlowObject));

        var implicitViewLoad = await LoadAs(viewerId, null);
        AssertEqual(null, VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(implicitViewLoad.ReactFlowObject));

        var editLoad = await LoadAs(viewerId, ResourceAccessTypeEnum.Edit);
        AssertEqual(ResourceAccessTypeEnum.Edit, editLoad.AccessLevel);
        AssertEqual("plain-transcript-secret-1234", VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(editLoad.ReactFlowObject));

        var ownerLoad = await LoadAs(creatorId, ResourceAccessTypeEnum.View);
        AssertEqual(ResourceAccessTypeEnum.Owner, ownerLoad.AccessLevel);
        AssertEqual("plain-transcript-secret-1234", VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(ownerLoad.ReactFlowObject));
    }

    private static async Task RunVersionHistoryRedactionCase()
    {
        const string secret = "plain-transcript-secret-1234";
        var flow = new Flow
        {
            Id = Guid.NewGuid(),
            Type = FlowTypesEnum.VoiceAgent,
            Name = "Support Agent",
            CreatedByUserId = Guid.NewGuid(),
        };
        var history = new FlowVersionHistory
        {
            Id = Guid.NewGuid(),
            FlowVersion = new FlowVersion { Id = Guid.NewGuid(), FlowId = flow.Id, Flow = flow },
            ReactFlowObject = WebhookGraph(true, "https://hooks.example.com/transcript", secret),
            CreatedOn = DateTimeOffset.UtcNow,
            LastModifiedOn = DateTimeOffset.UtcNow,
        };

        foreach (var canEdit in new[] { false, true })
        {
            FlowVersion? cloned = null;
            var historyRepo = CreateProxy<IFlowVersionHistoryRepo>((method, args) => method.Name switch
            {
                "GetByConditionAsync" => QueryInMemory(
                    new[] { history },
                    (Expression<Func<FlowVersionHistory, bool>>)args![0]!),
                "InsertAsync" => Task.CompletedTask,
                _ => throw new NotSupportedException(method.Name),
            });
            var flowRepo = CreateProxy<IFlowRepo>((method, args) => method.Name switch
            {
                "GetByConditionAsync" => QueryInMemory(
                    Array.Empty<Flow>(),
                    (Expression<Func<Flow, bool>>)args![0]!),
                "InsertAsync" => Task.CompletedTask,
                _ => throw new NotSupportedException(method.Name),
            });
            var flowVersionRepo = CreateProxy<IFlowVersionRepo>((method, args) =>
            {
                if (method.Name != "InsertAsync")
                    throw new NotSupportedException(method.Name);
                cloned = (FlowVersion)args![0]!;
                return Task.CompletedTask;
            });
            var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
            {
                "get_FlowVersionHistoryRepo" => historyRepo,
                "get_FlowRepo" => flowRepo,
                "get_FlowVersionRepo" => flowVersionRepo,
                "SaveAsync" => Task.FromResult(true),
                _ => throw new NotSupportedException(method.Name),
            });
            var level = canEdit ? ResourceAccessTypeEnum.Edit : ResourceAccessTypeEnum.View;
            var accessService = CreateProxy<IResourceUserAccessService>((method, args) => method.Name switch
            {
                "GetResourceAccessAsync" => Task.FromResult<(bool HasAccess, ResourceAccessTypeEnum? AccessLevel)>(
                    (((ResourceAccessTypeEnum[])args![5]!).Contains(level), level)),
                _ => throw new NotSupportedException(method.Name),
            });
            var service = new FlowVersionHistoryService(
                NullLogger<FlowVersionHistoryService>.Instance,
                unitOfWork,
                new HttpContextAccessor { HttpContext = new DefaultHttpContext() },
                new EnvironmentConfig(),
                accessService);
            var expected = canEdit ? secret : null;

            var detail = await service.GetByIdAsync(history.Id);
            AssertEqual(200, detail.StatusCode, detail.Message);
            AssertEqual(expected, VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(detail.Data!.ReactFlowObject));

            await service.CloneFlowAsync(new FlowVersionHistoryDto { Id = history.Id });
            AssertTrue(cloned is not null);
            AssertEqual(expected, VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(cloned!.ReactFlowObject));
        }
    }

    private static async Task RunDispatcherScopingAndSkipCases()
    {
        var scoped = new DispatcherContext();
        var (scopedDispatcher, scopedHandler) = scoped.Build();

        AssertEqual(false, await scopedDispatcher.DispatchAsync(
            scoped.TenantId, Guid.NewGuid(), scoped.ConversationId));
        AssertEqual(false, await scopedDispatcher.DispatchAsync(
            Guid.NewGuid(), scoped.UserId, scoped.ConversationId));
        AssertEqual(false, await scopedDispatcher.DispatchAsync(
            scoped.TenantId, scoped.UserId, Guid.NewGuid()));
        scoped.Conversation.Channel = ConversationChannelEnum.Chat;
        AssertEqual(false, await scopedDispatcher.DispatchAsync(
            scoped.TenantId, scoped.UserId, scoped.ConversationId));
        AssertEqual(0, scopedHandler.Requests.Count);

        var disabled = new DispatcherContext();
        disabled.FlowVersion.ReactFlowObject = WebhookGraph(false, disabled.WebhookUrl, disabled.Secret);
        await AssertSkipped(disabled);

        var legacySecret = new DispatcherContext();
        legacySecret.FlowVersion.ReactFlowObject = WebhookGraph(
            true, legacySecret.WebhookUrl, null, credentialSecret: true);
        await AssertSkipped(legacySecret);

        var blankUrl = new DispatcherContext();
        blankUrl.FlowVersion.ReactFlowObject = WebhookGraph(true, "", blankUrl.Secret);
        await AssertSkipped(blankUrl);

        var unrelatedFlow = new DispatcherContext();
        unrelatedFlow.Flow.Type = FlowTypesEnum.ChatAgent;
        await AssertSkipped(unrelatedFlow);

        var missingVersion = new DispatcherContext();
        missingVersion.FlowVersions.Clear();
        await AssertSkipped(missingVersion);

        var agentless = new DispatcherContext();
        agentless.Conversation.FlowVersionId = null;
        await AssertSkipped(agentless);

        var missingOwner = new DispatcherContext();
        missingOwner.Users.Clear();
        await AssertSkipped(missingOwner);

        var blankOwner = new DispatcherContext();
        blankOwner.Owner.UserName = "   ";
        await AssertSkipped(blankOwner);
    }

    private static async Task AssertSkipped(DispatcherContext context)
    {
        var (dispatcher, handler) = context.Build();
        var dispatched = await dispatcher.DispatchAsync(
            context.TenantId,
            context.UserId,
            context.ConversationId);

        AssertEqual(true, dispatched);
        AssertEqual(0, handler.Requests.Count);
    }

    private static async Task RunDispatcherDeliveryCase()
    {
        var context = new DispatcherContext(recordedMode: VoiceHistoryMetadata.ModeTest);
        var (dispatcher, handler) = context.Build();

        var dispatched = await dispatcher.DispatchAsync(
            context.TenantId,
            context.UserId,
            context.ConversationId);

        AssertEqual(true, dispatched);
        AssertEqual(1, handler.Requests.Count);
        var request = handler.Requests.Single();
        AssertEqual(HttpMethod.Post, request.Method);
        AssertEqual(
            $"https://pipeline.test/api/chat/conversations/{context.ConversationId}/transcript-webhook",
            request.Uri.ToString());
        AssertEqual("dev", request.Headers["X-Env-Type"]);
        AssertEqual(context.SpaceId.ToString(), request.Headers["X-Space-Id"]);
        AssertTrue(request.Headers["Authorization"].StartsWith("Bearer ", StringComparison.Ordinal));

        var jwt = new JwtSecurityTokenHandler().ReadJwtToken(
            request.Headers["Authorization"]["Bearer ".Length..]);
        AssertEqual(context.TenantId.ToString(), jwt.Claims.Single(claim => claim.Type == "tntid").Value);
        AssertEqual(context.UserId.ToString(), jwt.Claims.Single(claim => claim.Type == "uid").Value);
        AssertEqual("owner@example.com", jwt.Claims.Single(claim => claim.Type == "uname").Value);

        using var body = JsonDocument.Parse(request.Body!);
        var root = body.RootElement;
        AssertEqual(context.WebhookUrl, root.GetProperty("webhook_url").GetString());
        AssertEqual(context.Secret, root.GetProperty("webhook_secret").GetString());
        AssertEqual(context.EndedAt.UtcDateTime.ToString("O"), root.GetProperty("ended_at").GetString());
        AssertEqual("test", root.GetProperty("mode").GetString());
        AssertEqual($"voice-transcript-{context.ConversationId}", root.GetProperty("idempotency_key").GetString());
        var identity = root.GetProperty("agent_identity");
        AssertEqual(context.FlowId, identity.GetProperty("id").GetGuid());
        AssertEqual("Support Agent", identity.GetProperty("name").GetString());
        AssertEqual(context.FlowVersionId, identity.GetProperty("versionId").GetGuid());
    }

    private static async Task RunDispatcherFailureCases()
    {
        var unsigned = new DispatcherContext();
        unsigned.Flow.SpaceId = null;
        unsigned.FlowVersion.ReactFlowObject = WebhookGraph(
            true, unsigned.WebhookUrl, null);
        var (unsignedDispatcher, unsignedHandler) = unsigned.Build(
            (_, _) => Task.FromResult(new HttpResponseMessage(HttpStatusCode.InternalServerError)));
        AssertEqual(true, await unsignedDispatcher.DispatchAsync(
            unsigned.TenantId, unsigned.UserId, unsigned.ConversationId));
        AssertEqual(1, unsignedHandler.Requests.Count);
        var unsignedRequest = unsignedHandler.Requests.Single();
        AssertEqual("prod", unsignedRequest.Headers["X-Env-Type"]);
        AssertTrue(!unsignedRequest.Headers.ContainsKey("X-Space-Id"));
        using (var body = JsonDocument.Parse(unsignedRequest.Body!))
        {
            AssertEqual(JsonValueKind.Null, body.RootElement.GetProperty("webhook_secret").ValueKind);
            AssertEqual("live", body.RootElement.GetProperty("mode").GetString());
        }

        var failureResponses = new (string Name, Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> Respond)[]
        {
            ("blocked target", (_, _) => Task.FromResult(new HttpResponseMessage(HttpStatusCode.BadRequest))),
            ("upstream failure", (_, _) => Task.FromResult(new HttpResponseMessage(HttpStatusCode.BadGateway))),
            ("transport failure", (_, _) => Task.FromException<HttpResponseMessage>(
                new HttpRequestException("boom"))),
            ("timeout", (_, _) => Task.FromException<HttpResponseMessage>(
                new OperationCanceledException())),
        };

        foreach (var (name, respond) in failureResponses)
        {
            var context = new DispatcherContext();
            var (dispatcher, handler) = context.Build(respond);
            var dispatched = await dispatcher.DispatchAsync(
                context.TenantId, context.UserId, context.ConversationId);

            AssertEqual(true, dispatched, name);
            AssertEqual(1, handler.Requests.Count, name);
        }
    }

    private static string WebhookGraph(
        bool? enabled,
        string? url,
        string? secret,
        bool credentialSecret = false)
    {
        var inputs = new List<string>();
        if (enabled is not null)
            inputs.Add($$"""{ "key": "__TranscriptWebhookEnabled__Voice", "value": {{(enabled.Value ? "true" : "false")}} }""");
        if (url is not null)
            inputs.Add($$"""{ "key": "__TranscriptWebhookUrl__Voice", "value": "{{url}}" }""");
        if (credentialSecret)
            inputs.Add("""{ "key": "__TranscriptWebhookSecret__Voice", "value": { "credential_name": "Billing signer" } }""");
        else if (secret is not null)
            inputs.Add($$"""{ "key": "__TranscriptWebhookSecret__Voice", "value": "{{secret}}" }""");

        return $$"""
            {
              "nodes": [
                {
                  "id": "voice-node-1",
                  "type": "aiNode",
                  "data": {
                    "name": "CreateVoiceAIAgent",
                    "inputs": [{{string.Join(", ", inputs)}}]
                  }
                }
              ],
              "edges": []
            }
            """;
    }

    private sealed class DispatcherContext
    {
        public Guid TenantId { get; } = Guid.NewGuid();
        public Guid UserId { get; } = Guid.NewGuid();
        public Guid ConversationId { get; } = Guid.NewGuid();
        public Guid FlowId { get; } = Guid.NewGuid();
        public Guid FlowVersionId { get; } = Guid.NewGuid();
        public Guid SpaceId { get; } = Guid.NewGuid();
        public DateTimeOffset EndedAt { get; } = new(2026, 2, 3, 4, 5, 6, TimeSpan.Zero);
        public string WebhookUrl { get; } = "https://hooks.example.com/transcript?token=abc";
        public string Secret { get; } = "plain-transcript-secret-1234";
        public Flow Flow { get; }
        public FlowVersion FlowVersion { get; }
        public Conversation Conversation { get; }
        public WorkspaceUser Owner { get; }
        public List<Conversation> Conversations { get; } = new();
        public List<FlowVersion> FlowVersions { get; } = new();
        public List<ConversationMessage> Messages { get; } = new();
        public List<WorkspaceUser> Users { get; } = new();

        public DispatcherContext(string? recordedMode = null)
        {
            Flow = new Flow
            {
                Id = FlowId,
                TenantId = TenantId,
                Type = FlowTypesEnum.VoiceAgent,
                Name = "Support Agent",
                SpaceId = SpaceId,
            };
            FlowVersion = new FlowVersion
            {
                Id = FlowVersionId,
                TenantId = TenantId,
                FlowId = FlowId,
                Flow = Flow,
                IsPublished = true,
                ReactFlowObject = WebhookGraph(true, WebhookUrl, Secret),
            };
            Conversation = new Conversation
            {
                Id = ConversationId,
                TenantId = TenantId,
                UserId = UserId,
                Channel = ConversationChannelEnum.Voice,
                FlowVersionId = FlowVersionId,
                LastModifiedOn = EndedAt,
            };
            Owner = new WorkspaceUser
            {
                Id = UserId,
                TenantId = TenantId,
                UserName = "owner@example.com",
                FirstName = "Owner",
                LastName = "User",
            };
            Conversations.Add(Conversation);
            FlowVersions.Add(FlowVersion);
            Users.Add(Owner);

            if (recordedMode is not null)
            {
                Messages.Add(new ConversationMessage
                {
                    Id = Guid.NewGuid(),
                    TenantId = TenantId,
                    ConversationId = ConversationId,
                    Content = "voice-history",
                    Role = ConversationMessageSenderEnum.System,
                    Metadata = VoiceHistoryMetadata.BuildSessionMetadata(recordedMode, null),
                    CreatedOn = EndedAt.AddSeconds(-5),
                });
            }
        }

        public (VoiceTranscriptWebhookDispatcher Dispatcher, RecordingHandler Handler) Build(
            Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>>? respond = null)
        {
            respond ??= (_, _) => Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(
                    """{"accepted":true}""",
                    Encoding.UTF8,
                    "application/json"),
            });

            var conversationRepo = CreateProxy<IConversationRepo>((method, args) => method.Name switch
            {
                "GetByConditionAsync" => QueryInMemory(
                    Conversations,
                    (Expression<Func<Conversation, bool>>)args![0]!),
                _ => throw new NotSupportedException(method.Name),
            });
            var flowVersionRepo = CreateProxy<IFlowVersionRepo>((method, args) => method.Name switch
            {
                "GetByConditionAsync" => QueryInMemory(
                    FlowVersions,
                    (Expression<Func<FlowVersion, bool>>)args![0]!),
                _ => throw new NotSupportedException(method.Name),
            });
            var messageRepo = CreateProxy<IConversationMessageRepo>((method, args) => method.Name switch
            {
                "GetByConditionAsync" => QueryInMemory(
                    Messages,
                    (Expression<Func<ConversationMessage, bool>>)args![0]!),
                _ => throw new NotSupportedException(method.Name),
            });
            var userRepo = CreateProxy<IWorkspaceUserRepo>((method, args) => method.Name switch
            {
                "GetByConditionAsync" => QueryInMemory(
                    Users,
                    (Expression<Func<WorkspaceUser, bool>>)args![0]!),
                _ => throw new NotSupportedException(method.Name),
            });
            var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
            {
                "get_ConversationRepo" => conversationRepo,
                "get_FlowVersionRepo" => flowVersionRepo,
                "get_ConversationMessageRepo" => messageRepo,
                "get_WorkspaceUserRepo" => userRepo,
                _ => throw new NotSupportedException(method.Name),
            });

            var environmentConfig = new EnvironmentConfig
            {
                LlmPipelineApiBaseUrl = "https://pipeline.test",
                AppBaseUrl = "localhost",
                JwtSecretKey = new string('k', 64),
                JwtValidityInMinutes = 15,
            };
            var handler = new RecordingHandler(respond);
            var dispatcher = new VoiceTranscriptWebhookDispatcher(
                unitOfWork,
                new FakeHttpClientFactory(handler),
                environmentConfig,
                NullLogger<VoiceTranscriptWebhookDispatcher>.Instance);
            return (dispatcher, handler);
        }
    }

    internal static IQueryable<T> QueryInMemory<T>(
        IReadOnlyList<T> items,
        Expression<Func<T, bool>> predicate) =>
        new TestAsyncEnumerable<T>(items.Where(predicate.Compile()).ToList());

    internal static T CreateProxy<T>(Func<MethodInfo, object?[]?, object?> handler) where T : class
    {
        var proxy = DispatchProxy.Create<T, TestDispatchProxy>();
        ((TestDispatchProxy)(object)proxy).Handler = handler;
        return proxy;
    }

    public class TestDispatchProxy : DispatchProxy
    {
        public Func<MethodInfo, object?[]?, object?> Handler { get; set; } = null!;

        protected override object? Invoke(MethodInfo? targetMethod, object?[]? args) =>
            Handler(targetMethod!, args);
    }

    private sealed class RecordingHandler(
        Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> respond) : HttpMessageHandler
    {
        public List<RecordedRequest> Requests { get; } = new();

        protected override async Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request,
            CancellationToken cancellationToken)
        {
            var body = request.Content is null
                ? null
                : await request.Content.ReadAsStringAsync(cancellationToken);
            var headers = request.Headers.ToDictionary(
                header => header.Key,
                header => string.Join(",", header.Value),
                StringComparer.OrdinalIgnoreCase);
            Requests.Add(new RecordedRequest(request.Method, request.RequestUri!, headers, body));
            return await respond(request, cancellationToken);
        }
    }

    private sealed record RecordedRequest(
        HttpMethod Method,
        Uri Uri,
        IReadOnlyDictionary<string, string> Headers,
        string? Body);

    private sealed class FakeHttpClientFactory(HttpMessageHandler handler) : IHttpClientFactory
    {
        public HttpClient CreateClient(string name) => new(handler, disposeHandler: false);
    }

    private sealed class QueryCallNormalizer : ExpressionVisitor
    {
        protected override Expression VisitMethodCall(MethodCallExpression node)
        {
            if (node.Method.DeclaringType == typeof(EntityFrameworkQueryableExtensions)
                && (node.Method.Name == nameof(EntityFrameworkQueryableExtensions.IgnoreQueryFilters)
                    || node.Method.Name == nameof(EntityFrameworkQueryableExtensions.AsNoTracking)
                    || node.Method.Name == nameof(EntityFrameworkQueryableExtensions.Include)
                    || node.Method.Name == nameof(EntityFrameworkQueryableExtensions.ThenInclude)))
                return Visit(node.Arguments[0]);

            return base.VisitMethodCall(node);
        }
    }

    private sealed class TestAsyncQueryProvider<TEntity>(IQueryProvider inner) : IAsyncQueryProvider
    {
        public IQueryable CreateQuery(Expression expression) =>
            new TestAsyncEnumerable<TEntity>(Normalize(expression));

        public IQueryable<TElement> CreateQuery<TElement>(Expression expression) =>
            new TestAsyncEnumerable<TElement>(Normalize(expression));

        public object? Execute(Expression expression) =>
            inner.Execute(Normalize(expression));

        public TResult Execute<TResult>(Expression expression) =>
            inner.Execute<TResult>(Normalize(expression));

        public TResult ExecuteAsync<TResult>(Expression expression, CancellationToken cancellationToken)
        {
            var resultType = typeof(TResult).GetGenericArguments()[0];
            var result = typeof(IQueryProvider)
                .GetMethod(nameof(IQueryProvider.Execute), 1, [typeof(Expression)])!
                .MakeGenericMethod(resultType)
                .Invoke(inner, [Normalize(expression)]);
            return (TResult)typeof(Task)
                .GetMethod(nameof(Task.FromResult))!
                .MakeGenericMethod(resultType)
                .Invoke(null, [result])!;
        }

        private static Expression Normalize(Expression expression) =>
            new QueryCallNormalizer().Visit(expression);
    }

    private sealed class TestAsyncEnumerable<T> : EnumerableQuery<T>, IAsyncEnumerable<T>, IQueryable<T>
    {
        public TestAsyncEnumerable(IEnumerable<T> enumerable) : base(enumerable)
        {
        }

        public TestAsyncEnumerable(Expression expression) : base(expression)
        {
        }

        public IAsyncEnumerator<T> GetAsyncEnumerator(CancellationToken cancellationToken = default) =>
            new TestAsyncEnumerator<T>(this.AsEnumerable().GetEnumerator());

        IQueryProvider IQueryable.Provider => new TestAsyncQueryProvider<T>(this);
    }

    private sealed class TestAsyncEnumerator<T>(IEnumerator<T> inner) : IAsyncEnumerator<T>
    {
        public T Current => inner.Current;

        public ValueTask<bool> MoveNextAsync() => new(inner.MoveNext());

        public ValueTask DisposeAsync()
        {
            inner.Dispose();
            return ValueTask.CompletedTask;
        }
    }
}
