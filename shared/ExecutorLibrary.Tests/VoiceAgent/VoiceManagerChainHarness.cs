using System.Collections;
using System.Linq.Expressions;
using System.Reflection;
using AspNetToolkit.Enums;
using Microsoft.EntityFrameworkCore.Query;
using WorkspaceAPIs.Enums;
using WorkspaceAPIs.Repos;
using WorkspaceAPIs.Services;
using static ExecutorLibrary.Tests.TestHarness;

namespace ExecutorLibrary.Tests.VoiceAgent;

/// <summary>
/// Validates the VoiceAgent manager registry loader against published and unpublished manager versions.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class VoiceManagerChainHarness
{
    public static int Run()
    {
        var failures = 0;

        failures += RunCase("M1 published accessible manager loads by default", () =>
            RunPublishedManagerCase().GetAwaiter().GetResult());

        failures += RunCase("M2 unpublished manager is rejected unless allowed", () =>
            RunUnpublishedManagerRejectedCase().GetAwaiter().GetResult());

        failures += RunCase("M3 unpublished accessible manager loads when allowed", () =>
            RunUnpublishedManagerAllowedCase().GetAwaiter().GetResult());

        failures += RunCase("M4 unpublished inaccessible manager reports NoAccess when allowed", () =>
            RunUnpublishedNoAccessCase().GetAwaiter().GetResult());

        failures += RunCase("M5 missing manager reports NotPublishedVoiceAgent when unpublished allowed", () =>
            RunMissingManagerCase().GetAwaiter().GetResult());

        Console.WriteLine($"\nManager chain results: {(failures == 0 ? "ALL PASSED" : $"{failures} FAILED")}");
        return failures;
    }

    private static async Task RunPublishedManagerCase()
    {
        var tenantId = Guid.NewGuid();
        var rootFlowId = Guid.NewGuid();
        var managerFlowId = Guid.NewGuid();
        var published = ManagerVersion(managerFlowId, tenantId, isPublished: true);

        var registry = await LoadAsync(
            tenantId,
            rootFlowId,
            [managerFlowId],
            [published],
            [managerFlowId],
            allowUnpublishedManagers: false);

        AssertEqual(VoiceManagerRegistryStatus.Ok, registry.Status);
        AssertEqual(1, registry.Levels.Count);
        AssertEqual(published.Id, registry.Levels[0].Version?.Id);
    }

    private static async Task RunUnpublishedManagerRejectedCase()
    {
        var tenantId = Guid.NewGuid();
        var rootFlowId = Guid.NewGuid();
        var managerFlowId = Guid.NewGuid();
        var unpublished = ManagerVersion(managerFlowId, tenantId, isPublished: false);

        var registry = await LoadAsync(
            tenantId,
            rootFlowId,
            [managerFlowId],
            [unpublished],
            [managerFlowId],
            allowUnpublishedManagers: false);

        AssertEqual(VoiceManagerRegistryStatus.NotPublishedVoiceAgent, registry.Status);
        AssertEqual(managerFlowId.ToString(), registry.FailedTarget);
        AssertEqual(0, registry.Levels.Count);
    }

    private static async Task RunUnpublishedManagerAllowedCase()
    {
        var tenantId = Guid.NewGuid();
        var rootFlowId = Guid.NewGuid();
        var managerFlowId = Guid.NewGuid();
        var unpublished = ManagerVersion(managerFlowId, tenantId, isPublished: false);

        var registry = await LoadAsync(
            tenantId,
            rootFlowId,
            [managerFlowId],
            [unpublished],
            [managerFlowId],
            allowUnpublishedManagers: true);

        AssertEqual(VoiceManagerRegistryStatus.Ok, registry.Status);
        AssertEqual(1, registry.Levels.Count);
        AssertEqual(unpublished.Id, registry.Levels[0].Version?.Id);
    }

    private static async Task RunUnpublishedNoAccessCase()
    {
        var tenantId = Guid.NewGuid();
        var rootFlowId = Guid.NewGuid();
        var managerFlowId = Guid.NewGuid();
        var unpublished = ManagerVersion(managerFlowId, tenantId, isPublished: false);

        var registry = await LoadAsync(
            tenantId,
            rootFlowId,
            [managerFlowId],
            [unpublished],
            [],
            allowUnpublishedManagers: true);

        AssertEqual(VoiceManagerRegistryStatus.NoAccess, registry.Status);
        AssertEqual(managerFlowId.ToString(), registry.FailedTarget);
        AssertEqual(0, registry.Levels.Count);
    }

    private static async Task RunMissingManagerCase()
    {
        var tenantId = Guid.NewGuid();
        var rootFlowId = Guid.NewGuid();
        var managerFlowId = Guid.NewGuid();

        var registry = await LoadAsync(
            tenantId,
            rootFlowId,
            [managerFlowId],
            [],
            [managerFlowId],
            allowUnpublishedManagers: true);

        AssertEqual(VoiceManagerRegistryStatus.NotPublishedVoiceAgent, registry.Status);
        AssertEqual(managerFlowId.ToString(), registry.FailedTarget);
        AssertEqual(0, registry.Levels.Count);
    }

    private static Task<VoiceManagerRegistry> LoadAsync(
        Guid tenantId,
        Guid rootFlowId,
        IReadOnlyList<Guid> targetFlowIds,
        IReadOnlyList<FlowVersion> versions,
        IReadOnlyList<Guid> accessibleFlowIds,
        bool allowUnpublishedManagers)
    {
        var managerTargets = new JsonArray();
        foreach (var targetFlowId in targetFlowIds)
            managerTargets.Add(targetFlowId.ToString());

        var nodeConfig = new JsonObject
        {
            [VoiceAgentGraphHelpers.ManagerAgentsKey] = managerTargets,
        };

        var flowVersionRepo = CreateProxy<IFlowVersionRepo>((method, args) => method.Name switch
        {
            "GetByConditionAsync" => QueryVersions(
                versions,
                (Expression<Func<FlowVersion, bool>>)args![0]!),
            _ => throw new NotSupportedException(method.Name),
        });
        var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
        {
            "get_FlowVersionRepo" => flowVersionRepo,
            _ => throw new NotSupportedException(method.Name),
        });
        var accessService = CreateProxy<IResourceUserAccessService>((method, args) => method.Name switch
        {
            "GetResourceAccessAsync" => Task.FromResult(
                (accessibleFlowIds.Contains((Guid)args![1]!), (ResourceAccessTypeEnum?)ResourceAccessTypeEnum.View)),
            _ => throw new NotSupportedException(method.Name),
        });

        return VoiceAgentManagerChainHelpers.LoadManagerRegistryAsync(
            unitOfWork,
            accessService,
            rootFlowId,
            nodeConfig,
            Guid.NewGuid(),
            tenantId,
            allowUnpublishedManagers: allowUnpublishedManagers);
    }

    private static FlowVersion ManagerVersion(
        Guid flowId,
        Guid tenantId,
        bool isPublished,
        int versionNumber = 1) =>
        new()
        {
            Id = Guid.NewGuid(),
            FlowId = flowId,
            TenantId = tenantId,
            IsPublished = isPublished,
            IsArchived = false,
            VersionNumber = versionNumber,
            ReactFlowObject = """
                {
                  "nodes": [{
                    "id": "voice-node-1",
                    "type": "aiNode",
                    "data": {
                      "name": "CreateVoiceAIAgent",
                      "inputs": [
                        { "key": "__Goal__Voice", "value": "Help the caller." }
                      ]
                    }
                  }],
                  "edges": []
                }
                """,
            Flow = new Flow
            {
                Id = flowId,
                TenantId = tenantId,
                Name = $"Manager {flowId:N}",
                Type = FlowTypesEnum.VoiceAgent,
            },
        };

    private static IQueryable<FlowVersion> QueryVersions(
        IReadOnlyList<FlowVersion> versions,
        Expression<Func<FlowVersion, bool>> predicate) =>
        new FakeAsyncQueryable<FlowVersion>(
            versions.Where(predicate.Compile()).ToList());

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

    private sealed class FakeAsyncQueryable<T>(IReadOnlyList<T> items) : IQueryable<T>, IAsyncEnumerable<T>
    {
        public Type ElementType => typeof(T);
        public Expression Expression => Expression.Constant(this);
        public IQueryProvider Provider => new FakeAsyncQueryProvider<T>(items);
        public IEnumerator<T> GetEnumerator() => items.GetEnumerator();
        IEnumerator IEnumerable.GetEnumerator() => GetEnumerator();

        public IAsyncEnumerator<T> GetAsyncEnumerator(CancellationToken cancellationToken = default) =>
            new TestAsyncEnumerator<T>(items.GetEnumerator());
    }

    private sealed class FakeAsyncQueryProvider<T>(IReadOnlyList<T> items) : IAsyncQueryProvider
    {
        public IQueryable CreateQuery(Expression expression) => new FakeAsyncQueryable<T>(items);

        public IQueryable<TElement> CreateQuery<TElement>(Expression expression) =>
            new FakeAsyncQueryable<TElement>(items.Cast<TElement>().ToList());

        public object? Execute(Expression expression) =>
            throw new NotSupportedException("The manager loader executes asynchronously.");

        public TResult Execute<TResult>(Expression expression)
        {
            if (typeof(TResult) == typeof(List<T>))
                return (TResult)(object)items.ToList();
            throw new NotSupportedException($"Unsupported result type '{typeof(TResult).Name}'.");
        }

        public TResult ExecuteAsync<TResult>(Expression expression, CancellationToken cancellationToken)
        {
            var resultType = typeof(TResult).GetGenericArguments()[0];
            var result = typeof(IQueryProvider)
                .GetMethod(nameof(IQueryProvider.Execute), 1, [typeof(Expression)])!
                .MakeGenericMethod(resultType)
                .Invoke(this, [expression]);
            return (TResult)typeof(Task)
                .GetMethod(nameof(Task.FromResult))!
                .MakeGenericMethod(resultType)
                .Invoke(null, [result])!;
        }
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
