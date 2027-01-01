using System.Linq.Expressions;
using System.Security.Claims;
using AspNetToolkit.Config;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.Logging.Abstractions;
using WorkspaceAPIs.DTOs;
using WorkspaceAPIs.Entities;
using WorkspaceAPIs.Enums;
using WorkspaceAPIs.Repos;
using WorkspaceAPIs.Services;
using static ExecutorLibrary.Tests.TestHarness;
using static ExecutorLibrary.Tests.VoiceAgent.VoiceTranscriptWebhookHarness;

namespace ExecutorLibrary.Tests.Flows;

/// <summary>
/// Validates who may read and copy an automation's version history.
/// Run with: dotnet run --project shared/ExecutorLibrary.Tests
/// </summary>
public static class FlowVersionHistoryAccessHarness
{
    public static int Run() =>
        Case("no access refuses every history action", null, tenantWide: false, canView: false, canEdit: false)
        + Case("view access reads and copies but adds no version", ResourceAccessTypeEnum.View, tenantWide: false, canView: true, canEdit: false)
        + Case("a tenant-wide automation is view only without a share", null, tenantWide: true, canView: true, canEdit: false)
        + Case("edit access allows every history action", ResourceAccessTypeEnum.Edit, tenantWide: false, canView: true, canEdit: true);

    private static int Case(string name, ResourceAccessTypeEnum? share, bool tenantWide, bool canView, bool canEdit) =>
        RunCase($"Version history: {name}", () => RunAccessCase(share, tenantWide, canView, canEdit).GetAwaiter().GetResult());

    private static async Task RunAccessCase(ResourceAccessTypeEnum? share, bool tenantWide, bool canView, bool canEdit)
    {
        var flow = new Flow { Id = Guid.NewGuid(), Name = "Invoices", CreatedByUserId = Guid.NewGuid(), IsTenantWideAccess = tenantWide };
        var version = new FlowVersion { Id = Guid.NewGuid(), FlowId = flow.Id, Flow = flow };
        var history = new FlowVersionHistory
        {
            Id = Guid.NewGuid(),
            FlowVersionId = version.Id,
            FlowVersion = version,
            CreatedOn = DateTimeOffset.UtcNow,
            LastModifiedOn = DateTimeOffset.UtcNow,
        };
        var newFlows = 0;
        var newVersions = 0;

        var historyRepo = CreateProxy<IFlowVersionHistoryRepo>((_, args) =>
            QueryInMemory(new[] { history }, (Expression<Func<FlowVersionHistory, bool>>)args![0]!));
        var flowRepo = CreateProxy<IFlowRepo>((method, args) =>
        {
            if (method.Name != "InsertAsync")
                return QueryInMemory(Array.Empty<Flow>(), (Expression<Func<Flow, bool>>)args![0]!);
            newFlows++;
            return Task.CompletedTask;
        });
        var versionRepo = CreateProxy<IFlowVersionRepo>((method, args) =>
        {
            if (method.Name != "InsertAsync")
                return QueryInMemory(new[] { version }, (Expression<Func<FlowVersion, bool>>)args![0]!);
            newVersions++;
            return Task.CompletedTask;
        });
        var unitOfWork = CreateProxy<IUnitOfWork>((method, _) => method.Name switch
        {
            "get_FlowVersionHistoryRepo" => historyRepo,
            "get_FlowRepo" => flowRepo,
            "get_FlowVersionRepo" => versionRepo,
            "SaveAsync" => Task.FromResult(true),
            _ => throw new NotSupportedException(method.Name),
        });
        var accessService = CreateProxy<IResourceUserAccessService>((_, args) =>
        {
            var allowed = (bool)args![4]! || (share is { } level && ((ResourceAccessTypeEnum[])args[5]!).Contains(level));
            return Task.FromResult<(bool HasAccess, ResourceAccessTypeEnum? AccessLevel)>((allowed, share));
        });
        var caller = new DefaultHttpContext { User = new ClaimsPrincipal(new ClaimsIdentity([new Claim("uid", Guid.NewGuid().ToString())])) };
        var service = new FlowVersionHistoryService(
            NullLogger<FlowVersionHistoryService>.Instance,
            unitOfWork,
            new HttpContextAccessor { HttpContext = caller },
            new EnvironmentConfig(),
            accessService);
        var read = canView ? 200 : 403;

        AssertEqual(read, (await service.GetAllAsync(version.Id)).StatusCode);
        AssertEqual(read, (await service.GetByIdAsync(history.Id)).StatusCode);
        AssertEqual(read, (await service.CloneFlowAsync(new FlowVersionHistoryDto { Id = history.Id })).StatusCode);
        AssertEqual(canView ? 1 : 0, newFlows);
        AssertEqual(canView ? 1 : 0, newVersions);
        AssertEqual(canEdit ? 200 : 403, (await service.CloneFlowVersionAsync(new FlowVersionHistoryDto { Id = history.Id })).StatusCode);
        AssertEqual((canView ? 1 : 0) + (canEdit ? 1 : 0), newVersions);
    }
}
