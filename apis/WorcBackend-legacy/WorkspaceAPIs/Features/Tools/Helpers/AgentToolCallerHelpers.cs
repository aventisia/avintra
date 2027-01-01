using ExecutorLibrary.Helpers;

namespace WorkspaceAPIs.Features.Tools.Helpers;

/// <summary>
/// Decides which saved agent version a built-in tool request may act as.
/// </summary>
public static class AgentToolCallerHelpers
{
    private const string VoiceFlowVersionClaim = "flow_version_id";

    /// <summary>
    /// Returns the agent a signed-in caller may use, and whether the caller can edit it.
    /// </summary>
    public static async Task<(Entities.FlowVersion Version, bool CanEdit)?> ResolveUserAgentAsync(
        HttpContext httpContext,
        IUnitOfWork unitOfWork,
        IResourceUserAccessService resourceUserAccessService,
        Guid tenantId,
        Guid agentRefId)
    {
        // IMPORTANT NOTE: the agent id is chosen by the caller, so the caller's own right to use that agent
        // decides, never the id alone.
        if (!Guid.TryParse(httpContext.User.FindFirstValue("uid"), out var userId))
        {
            return null;
        }

        var version = await FindVersionAsync(unitOfWork, tenantId, agentRefId)
            ?? await unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w => w.FlowId == agentRefId && w.TenantId == tenantId && !w.IsPublished)
                .IgnoreQueryFilters()
                .Include(w => w.Flow)
                .AsNoTracking()
                .OrderByDescending(w => w.CreatedOn)
                .FirstOrDefaultAsync();
        if (version?.Flow is null)
        {
            return null;
        }

        var canEdit = await unitOfWork.FlowRepo
            .GetByConditionAsync(ResourceFlowAccessHelpers.IsOwnedOrEditableBy(unitOfWork, userId, tenantId))
            .IgnoreQueryFilters()
            .AnyAsync(w => w.Id == version.FlowId && w.TenantId == tenantId);
        if (canEdit)
        {
            return (version, true);
        }

        if (version.IsPublished && version.IsArchived)
        {
            return null;
        }

        var (canUse, _) = await resourceUserAccessService.GetResourceAccessAsync(
            userId,
            version.Id,
            ResourceTypeEnum.FlowVersion,
            version.CreatedByUserId,
            version.IsTenantWideAccess,
            ResourceAccessTypeEnum.Owner,
            ResourceAccessTypeEnum.Edit,
            ResourceAccessTypeEnum.View);
        if (!canUse && !version.IsPublished)
        {
            (canUse, _) = await resourceUserAccessService.GetResourceAccessAsync(
                userId,
                version.FlowId,
                ResourceTypeEnum.Flow,
                version.Flow.CreatedByUserId,
                version.Flow.IsTenantWideAccess,
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.Edit,
                ResourceAccessTypeEnum.View);
        }

        return canUse ? (version, false) : null;
    }

    /// <summary>
    /// Returns the agent a voice worker acts for: the one that answered, or a handover target it names.
    /// </summary>
    public static async Task<Entities.FlowVersion?> ResolveVoiceAgentAsync(
        HttpContext httpContext,
        IUnitOfWork unitOfWork,
        IResourceUserAccessService resourceUserAccessService,
        Guid tenantId,
        Guid? activeRefId)
    {
        // IMPORTANT NOTE: a voice worker token is server-signed for the agent that answered and held only by the
        // worker, which names another agent after a handover; only that agent's configured handover targets count.
        if (!Guid.TryParse(httpContext.User.FindFirstValue(VoiceFlowVersionClaim), out var answeringId) ||
            !Guid.TryParse(httpContext.User.FindFirstValue("uid"), out var userId) ||
            await FindVersionAsync(unitOfWork, tenantId, answeringId) is not { } answering)
        {
            return null;
        }

        if (activeRefId is not { } activeId || activeId == answering.Id || activeId == answering.FlowId)
        {
            return answering;
        }

        var active = await FindVersionAsync(unitOfWork, tenantId, activeId);
        var rootConfig = VoiceAgentGraphHelpers.GetVoiceAgentNodeConfig(
            VoiceAgentGraphHelpers.TryParseFlow(answering.ReactFlowObject));
        if (active is null || rootConfig is null)
        {
            return null;
        }

        if (active.FlowId == answering.FlowId)
        {
            return answering;
        }

        var registry = await VoiceAgentManagerChainHelpers.LoadManagerRegistryAsync(
            unitOfWork,
            resourceUserAccessService,
            answering.FlowId,
            rootConfig,
            userId,
            tenantId,
            ignoreSpaceScope: true);

        return active.IsPublished && registry.Levels.Any(level => level.Version!.FlowId == active.FlowId)
            ? active
            : null;
    }

    /// <summary>
    /// Returns the named version when it is the running job's agent or a block or agent that run calls.
    /// </summary>
    public static async Task<Entities.FlowVersion?> FindRunVersionAsync(
        IUnitOfWork unitOfWork,
        QueueRunClaim runClaim,
        Guid flowVersionId)
    {
        var version = await FindVersionAsync(unitOfWork, runClaim.TenantId, flowVersionId);
        if (version is null || version.Id == runClaim.FlowVersionId)
        {
            return version;
        }

        var running = await FindVersionAsync(unitOfWork, runClaim.TenantId, runClaim.FlowVersionId);
        if (running is null)
        {
            return null;
        }

        var called = await ResourceFlowAccessHelpers.CollectAccessibleSubFlowVersionsAsync(
            unitOfWork,
            runClaim.TenantId,
            running,
            ReactFlowHelper.Parse(running.ReactFlowObject));
        return called.Any(w => w.Id == version.Id) ? version : null;
    }

    private static Task<Entities.FlowVersion?> FindVersionAsync(
        IUnitOfWork unitOfWork,
        Guid tenantId,
        Guid flowVersionId)
        => unitOfWork.FlowVersionRepo
            .GetByConditionAsync(w => w.Id == flowVersionId && w.TenantId == tenantId)
            .IgnoreQueryFilters()
            .Include(w => w.Flow)
            .AsNoTracking()
            .FirstOrDefaultAsync();
}
