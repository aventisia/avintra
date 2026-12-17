using System.Linq.Expressions;
using System.Net;
using System.Reflection;
using System.Security.Claims;
using System.Text;
using AspNetToolkit.Config;
using AspNetToolkit.Enums;
using AspNetToolkit.Services;
using Microsoft.AspNetCore.Http;
using Microsoft.EntityFrameworkCore.Query;
using Microsoft.Extensions.Logging.Abstractions;
using WorkspaceAPIs.Entities;
using WorkspaceAPIs.Enums;
using WorkspaceAPIs.Features.Chats.StreamingChat.DTOs;
using WorkspaceAPIs.Features.Chats.StreamingChat.Service;
using WorkspaceAPIs.Repos;
using WorkspaceAPIs.Services;

using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.ChatAgent;

/// <summary>
/// Validates that a non-temporary Chat Agent turn with a workspace-credential node
/// generates its title with the same resolved selection instead of the raw node config.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class ChatAgentTitleSelectionHarness
{
    /// <summary>Runs the Chat Agent title selection cases and returns the failure count.</summary>
    public static int Run()
    {
        var failures = 0;

        failures += RunCase("AgentTitleUsesResolvedWorkspaceCredentialModel", () =>
        {
            RunWorkspaceCredentialTitleCase().GetAwaiter().GetResult();
        });

        return failures;
    }

    private static async Task RunWorkspaceCredentialTitleCase()
    {
        const string credentialName = "Home chat node workspace credential";
        const string modelId = "home-chat-node-workspace-model";
        var credentialId = Guid.NewGuid();
        var tenantId = Guid.NewGuid();
        var userId = Guid.NewGuid();
        var conversationId = Guid.NewGuid();
        var flowId = Guid.NewGuid();
        var flowVersionId = Guid.NewGuid();

        var provider = new TenantModelProvider
        {
            Id = Guid.NewGuid(),
            TenantId = tenantId,
            ProviderType = LLMProviderTypesEnum.Anthropic,
            CredentialId = credentialId,
            EnabledModels = new List<EnabledModel>
            {
                new() { ModelId = modelId, Capability = "Text" },
            },
        };
        var credentialNames = new Dictionary<Guid, (string Name, bool IsTenantScope)>
        {
            [credentialId] = (credentialName, false),
        };

        var tenantProviderRepo = CreateProxy<ITenantModelProviderRepo>((method, _) => method.Name switch
        {
            "GetByConditionAsync" => new TestAsyncEnumerable<TenantModelProvider>(new[] { provider }),
            _ => throw new NotSupportedException(method.Name),
        });
        var vaultCredentialRepo = CreateProxy<IVaultCredentialRepo>((method, _) => method.Name switch
        {
            "GetProviderCredentialNamesAsync" => Task.FromResult(credentialNames),
            _ => throw new NotSupportedException(method.Name),
        });
        var conversationRepo = CreateProxy<IConversationRepo>((method, _) => method.Name switch
        {
            "GetByConditionAsync" => new TestAsyncEnumerable<Conversation>(Array.Empty<Conversation>()),
            _ => throw new NotSupportedException(method.Name),
        });
        var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
        {
            "get_TenantModelProviderRepo" => tenantProviderRepo,
            "get_VaultCredentialRepo" => vaultCredentialRepo,
            "get_ConversationRepo" => conversationRepo,
            _ => throw new NotSupportedException(method.Name),
        });

        var handler = new RecordingHandler();
        var httpClientFactory = new FakeHttpClientFactory(handler);
        var identity = new ClaimsIdentity(new[] { new Claim("uid", userId.ToString()) }, "Test");
        var httpContext = new DefaultHttpContext { User = new ClaimsPrincipal(identity) };
        httpContext.Request.Headers.Authorization = "Bearer test-token";
        var httpContextAccessor = new HttpContextAccessor { HttpContext = httpContext };
        var tenantService = new FakeTenantService { CurrentTenantId = tenantId };

        var service = new StreamingChatService(
            NullLogger<StreamingChatService>.Instance,
            unitOfWork,
            null!,
            null!,
            new EnvironmentConfig { LlmPipelineApiBaseUrl = "http://pipeline.test" },
            httpContextAccessor,
            tenantService,
            httpClientFactory,
            null!,
            null!,
            null!,
            null!);

        var nodeConfig = JsonNode.Parse($$"""
            {
              "__Prompt__Conversation": "You are a test assistant.",
              "__ModelConfig__Conversation": {
                "provider": "Anthropic",
                "model": "{{modelId}}",
                "credential_name": "",
                "max_output_tokens": 16
              }
            }
            """)!;
        var flowVersion = new FlowVersion
        {
            Id = flowVersionId,
            TenantId = tenantId,
            FlowId = flowId,
            IsPublished = true,
            Flow = new Flow
            {
                Id = flowId,
                TenantId = tenantId,
                Type = FlowTypesEnum.ChatAgent,
                Name = "Node title agent",
            },
        };
        var request = new StreamingChatRequestDto
        {
            FlowVersionId = flowVersionId,
            ConversationId = conversationId,
            IsTempChat = false,
            UserInput = "Hello",
        };

        var method = typeof(StreamingChatService).GetMethod(
            "StreamFromPipelineAsync",
            BindingFlags.Instance | BindingFlags.NonPublic)!;
        var stream = (IAsyncEnumerable<string>)method.Invoke(
            service,
            new object?[] { request, flowVersion, nodeConfig, CancellationToken.None })!;
        await foreach (var _ in stream)
        {
        }

        var normalizedRequest = handler.Requests.Single(r =>
            r.Uri.AbsolutePath.EndsWith("/api/chat/completions/normalized", StringComparison.Ordinal));
        var normalizedPayload = JsonNode.Parse(normalizedRequest.Body)!.AsObject();
        AssertEqual(credentialName, normalizedPayload["credential_name"]?.GetValue<string>());

        var titleRequest = handler.Requests.Single(r =>
            r.Uri.AbsolutePath.EndsWith("/api/v2/llm/generate", StringComparison.Ordinal));
        var titlePayload = JsonNode.Parse(titleRequest.Body)!.AsObject();
        AssertEqual("anthropic", titlePayload["provider"]?.GetValue<string>());
        AssertEqual(modelId, titlePayload["model"]?.GetValue<string>());
        AssertEqual(credentialName, titlePayload["credential_name"]?.GetValue<string>());
    }

    private static T CreateProxy<T>(Func<MethodInfo, object?[]?, object?> handler) where T : class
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

    private sealed class FakeTenantService : ICurrentTenantService
    {
        public Guid CurrentTenantId { get; set; }
        public Guid CurrentUserId { get; set; }
        public Guid CurrentSpaceId { get; set; }
        public ConfigureEnvironmentType CurrentEnvType { get; set; } = ConfigureEnvironmentType.Dev;
        public string CurrentTenantContainerName => "test";
        public Task<string> SetTenantAndUser(string tenantId, string userId) => Task.FromResult("pass");
    }

    private sealed class FakeHttpClientFactory(HttpMessageHandler handler) : IHttpClientFactory
    {
        public HttpClient CreateClient(string name) => new(handler, disposeHandler: false);
    }

    private sealed class RecordingHandler : HttpMessageHandler
    {
        public List<(Uri Uri, string Body)> Requests { get; } = new();

        protected override async Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request,
            CancellationToken cancellationToken)
        {
            var body = request.Content is null
                ? string.Empty
                : await request.Content.ReadAsStringAsync(cancellationToken);
            Requests.Add((request.RequestUri!, body));

            if (request.RequestUri!.AbsolutePath.EndsWith("/api/v2/llm/generate", StringComparison.Ordinal))
                return new HttpResponseMessage(HttpStatusCode.BadGateway) { Content = new StringContent("{}") };

            const string stream =
                "data: {\"type\":\"delta\",\"output\":\"Hello from the agent\"}\n\n" +
                "data: {\"type\":\"done\",\"output\":\"\"}\n\n";
            return new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(stream, Encoding.UTF8, "text/event-stream"),
            };
        }
    }

    private sealed class TestAsyncQueryProvider<TEntity>(IQueryProvider inner) : IAsyncQueryProvider
    {
        public IQueryable CreateQuery(Expression expression) => new TestAsyncEnumerable<TEntity>(expression);
        public IQueryable<TElement> CreateQuery<TElement>(Expression expression) =>
            new TestAsyncEnumerable<TElement>(expression);
        public object? Execute(Expression expression) => inner.Execute(expression);
        public TResult Execute<TResult>(Expression expression) => inner.Execute<TResult>(expression);

        public TResult ExecuteAsync<TResult>(Expression expression, CancellationToken cancellationToken)
        {
            var resultType = typeof(TResult).GetGenericArguments()[0];
            var result = typeof(IQueryProvider)
                .GetMethod(nameof(IQueryProvider.Execute), 1, new[] { typeof(Expression) })!
                .MakeGenericMethod(resultType)
                .Invoke(inner, new object[] { expression });
            return (TResult)typeof(Task)
                .GetMethod(nameof(Task.FromResult))!
                .MakeGenericMethod(resultType)
                .Invoke(null, new[] { result })!;
        }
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
