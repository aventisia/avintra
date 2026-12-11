namespace WorkspaceAPIs.Helpers;

/// <summary>Outcome of loading one published manager level.</summary>
public enum VoiceManagerLevelStatus
{
    /// <summary>The manager level is a published Voice agent the caller may use.</summary>
    Ok,

    /// <summary>No published Voice agent exists for the manager flow.</summary>
    NotPublishedVoiceAgent,

    /// <summary>The caller cannot access the manager flow.</summary>
    NoAccess,

    /// <summary>The published manager flow has no Voice AI node.</summary>
    NoVoiceNode,
}

/// <summary>One loaded manager level with its Voice AI node configuration.</summary>
public sealed class VoiceManagerLevel
{
    /// <summary>The load outcome.</summary>
    public VoiceManagerLevelStatus Status { get; init; }

    /// <summary>The published manager flow version when the load succeeded.</summary>
    public FlowVersion? Version { get; init; }

    /// <summary>The manager Voice AI node configuration when the load succeeded.</summary>
    public JsonObject? NodeConfig { get; init; }
}

/// <summary>Two-level manager chain loading shared by publish validation and runtime resolution.</summary>
public static class VoiceAgentManagerChainHelpers
{
    /// <summary>Loads one published manager level with type and access checks.</summary>
    public static async Task<VoiceManagerLevel> LoadManagerLevelAsync(
        IUnitOfWork unitOfWork,
        IResourceUserAccessService accessService,
        Guid userId,
        Guid tenantId,
        Guid managerFlowId,
        bool ignoreSpaceScope = false,
        CancellationToken cancellationToken = default)
    {
        IQueryable<FlowVersion> query = unitOfWork.FlowVersionRepo
            .GetByConditionAsync(w =>
                w.FlowId == managerFlowId &&
                w.TenantId == tenantId &&
                w.IsPublished &&
                !w.IsArchived)
            .Include(w => w.Flow);
        if (ignoreSpaceScope)
            query = query.IgnoreQueryFilters();
        var managerVersion = await query
            .OrderByDescending(w => w.VersionNumber)
            .AsNoTracking()
            .FirstOrDefaultAsync(cancellationToken);

        if (managerVersion?.Flow is null || managerVersion.Flow.Type != FlowTypesEnum.VoiceAgent)
            return new VoiceManagerLevel { Status = VoiceManagerLevelStatus.NotPublishedVoiceAgent };

        var (hasAccess, _) = await accessService.GetResourceAccessAsync(
            userId,
            managerVersion.FlowId,
            ResourceTypeEnum.Flow,
            managerVersion.Flow.CreatedByUserId,
            managerVersion.Flow.IsTenantWideAccess,
            ResourceAccessTypeEnum.Owner,
            ResourceAccessTypeEnum.Edit,
            ResourceAccessTypeEnum.View);

        if (!hasAccess)
            return new VoiceManagerLevel { Status = VoiceManagerLevelStatus.NoAccess };

        var managerConfig = VoiceAgentGraphHelpers.GetVoiceAgentNodeConfig(
            VoiceAgentGraphHelpers.TryParseFlow(managerVersion.ReactFlowObject));

        if (managerConfig is null)
            return new VoiceManagerLevel { Status = VoiceManagerLevelStatus.NoVoiceNode };

        return new VoiceManagerLevel
        {
            Status = VoiceManagerLevelStatus.Ok,
            Version = managerVersion,
            NodeConfig = managerConfig,
        };
    }

    /// <summary>Reads the manager target from a Voice AI node configuration.</summary>
    public static string? GetManagerTarget(JsonObject nodeConfig) =>
        nodeConfig.TryGetPropertyValue(VoiceAgentGraphHelpers.ManagerAgentKey, out var value)
        && value is JsonValue jsonValue
        && jsonValue.TryGetValue<string>(out var text)
        && !string.IsNullOrWhiteSpace(text)
            ? text.Trim()
            : null;
}
