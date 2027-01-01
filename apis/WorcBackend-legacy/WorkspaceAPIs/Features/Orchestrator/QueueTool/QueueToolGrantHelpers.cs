using ExecutorLibrary.Helpers;

namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Decides which agent an Avintra Queues tool request may act as.
/// </summary>
public static class QueueToolGrantHelpers
{
    private const string VoiceFlowVersionClaim = "flow_version_id";

    /// <summary>
    /// Returns the agent grant for the caller, or null when the caller may not run any of the actions as that agent.
    /// </summary>
    public static async Task<QueueRunClaim?> ResolveAsync(
        HttpContext httpContext,
        IUnitOfWork unitOfWork,
        IResourceUserAccessService resourceUserAccessService,
        EnvironmentConfig environmentConfig,
        Guid tenantId,
        ConfigureEnvironmentType envType,
        IReadOnlyCollection<string> actions)
    {
        var runClaim = await QueueAccessHelpers.GetRunClaimAsync(httpContext, environmentConfig, unitOfWork, tenantId);
        if (runClaim is not null)
        {
            return runClaim;
        }

        if (httpContext.User.Identity?.AuthenticationType == AllowVoiceWorkerAttribute.Scheme)
        {
            return await ResolveVoiceAsync(
                httpContext,
                unitOfWork,
                resourceUserAccessService,
                tenantId,
                envType);
        }

        // IMPORTANT NOTE: the agent header is chosen by the caller, so the caller's own right to use that agent
        // and the agent's saved actions decide the grant, never the header alone.
        if (!Guid.TryParse(httpContext.Request.Headers[QueueAccessHelpers.ToolAgentHeaderName], out var agentRefId) ||
            !Guid.TryParse(httpContext.User.FindFirstValue("uid"), out var userId))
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
            return CreateGrant(version, tenantId, envType);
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

        return canUse &&
            ResourceFlowAccessHelpers.GetQueuesToolActions(ReactFlowHelper.Parse(version.ReactFlowObject)).Overlaps(actions)
                ? CreateGrant(version, tenantId, envType)
                : null;
    }

    // IMPORTANT NOTE: a voice worker token is server-signed for the agent that answered and held only by the
    // worker, which names another agent after a handover; only that agent's configured handover targets count.
    private static async Task<QueueRunClaim?> ResolveVoiceAsync(
        HttpContext httpContext,
        IUnitOfWork unitOfWork,
        IResourceUserAccessService resourceUserAccessService,
        Guid tenantId,
        ConfigureEnvironmentType envType)
    {
        if (!Guid.TryParse(httpContext.User.FindFirstValue(VoiceFlowVersionClaim), out var answeringId) ||
            !Guid.TryParse(httpContext.User.FindFirstValue("uid"), out var userId) ||
            await FindVersionAsync(unitOfWork, tenantId, answeringId) is not { } answering)
        {
            return null;
        }

        if (!Guid.TryParse(httpContext.Request.Headers[QueueAccessHelpers.ToolAgentHeaderName], out var activeId) ||
            activeId == answering.Id ||
            activeId == answering.FlowId)
        {
            return CreateGrant(answering, tenantId, envType);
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
            return CreateGrant(answering, tenantId, envType);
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
            ? CreateGrant(active, tenantId, envType)
            : null;
    }

    private static Task<WorkspaceAPIs.Entities.FlowVersion?> FindVersionAsync(
        IUnitOfWork unitOfWork,
        Guid tenantId,
        Guid flowVersionId)
        => unitOfWork.FlowVersionRepo
            .GetByConditionAsync(w => w.Id == flowVersionId && w.TenantId == tenantId)
            .IgnoreQueryFilters()
            .Include(w => w.Flow)
            .AsNoTracking()
            .FirstOrDefaultAsync();

    // IMPORTANT NOTE: the request's environment is caller-chosen, so a draft never reaches Live queues.
    private static QueueRunClaim CreateGrant(
        WorkspaceAPIs.Entities.FlowVersion version,
        Guid tenantId,
        ConfigureEnvironmentType envType)
        => new(
            tenantId,
            Guid.Empty,
            version.FlowId,
            version.Id,
            version.IsPublished ? envType : ConfigureEnvironmentType.Dev,
            new HashSet<Guid> { version.FlowId });
}
