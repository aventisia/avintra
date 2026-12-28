namespace WorkspaceAPIs.Helpers;

/// <summary>Outcome of loading one published manager level.</summary>
public enum VoiceManagerLevelStatus
{
    /// <summary>The manager level is an accessible Voice agent the caller may use.</summary>
    Ok,

    /// <summary>No published Voice agent exists for the manager flow.</summary>
    NotPublishedVoiceAgent,

    /// <summary>The caller cannot access the manager flow.</summary>
    NoAccess,

    /// <summary>The manager flow has no Voice AI node.</summary>
    NoVoiceNode,
}

/// <summary>One loaded manager level with its Voice AI node configuration.</summary>
public sealed class VoiceManagerLevel
{
    /// <summary>The load outcome.</summary>
    public VoiceManagerLevelStatus Status { get; init; }

    /// <summary>The manager flow version when the load succeeded.</summary>
    public FlowVersion? Version { get; init; }

    /// <summary>The manager Voice AI node configuration when the load succeeded.</summary>
    public JsonObject? NodeConfig { get; init; }
}

/// <summary>Why a manager registry load reported an invalid selection.</summary>
public enum VoiceManagerRegistryStatus
{
    /// <summary>Every configured manager loaded or the selection is empty.</summary>
    Ok,

    /// <summary>A manager target is not a flow identifier.</summary>
    InvalidTarget,

    /// <summary>No published Voice agent exists for a manager flow.</summary>
    NotPublishedVoiceAgent,

    /// <summary>The caller cannot access a manager flow.</summary>
    NoAccess,

    /// <summary>The published manager flow has no Voice AI node.</summary>
    NoVoiceNode,

    /// <summary>The same manager is selected more than once.</summary>
    Duplicate,

    /// <summary>The voice agent selects itself as a manager.</summary>
    Self,

    /// <summary>The selection carries more managers than the limit.</summary>
    TooMany,
}

/// <summary>The loaded manager registry and why a target was rejected.</summary>
public sealed class VoiceManagerRegistry
{
    /// <summary>The load outcome.</summary>
    public VoiceManagerRegistryStatus Status { get; init; }

    /// <summary>The manager target that stopped the load, when one is known.</summary>
    public string? FailedTarget { get; init; }

    /// <summary>The readable manager levels, in configuration order.</summary>
    public List<VoiceManagerLevel> Levels { get; init; } = [];
}

/// <summary>Manager registry loading shared by publish validation and runtime resolution.</summary>
public static class VoiceAgentManagerChainHelpers
{
    /// <summary>The maximum number of manager agents one voice agent may select.</summary>
    public const int MaxManagerTargets = 10;

    /// <summary>The maximum delegation depth, indexed from the primary at zero.</summary>
    public const int MaxManagerDepth = MaxManagerTargets;

    /// <summary>Loads every manager configured on the root agent in configuration order.</summary>
    // IMPORTANT NOTE: only the root agent's manager list is loaded; a manager's own
    // manager list is ignored, so delegation never goes past the root's targets.
    public static async Task<VoiceManagerRegistry> LoadManagerRegistryAsync(
        IUnitOfWork unitOfWork,
        IResourceUserAccessService accessService,
        Guid rootFlowId,
        JsonObject nodeConfig,
        Guid userId,
        Guid tenantId,
        bool ignoreSpaceScope = false,
        CancellationToken cancellationToken = default,
        bool allowUnpublishedManagers = false)
    {
        var targets = GetManagerTargets(nodeConfig);
        if (targets.Count == 0)
            return new VoiceManagerRegistry();

        var visited = new HashSet<Guid> { rootFlowId };
        var candidates = new List<(Guid FlowId, string Target)>();
        VoiceManagerRegistryStatus? firstFailure = null;
        string? failedTarget = null;

        if (targets.Count > MaxManagerTargets)
        {
            firstFailure = VoiceManagerRegistryStatus.TooMany;
            failedTarget = targets[MaxManagerTargets];
        }

        foreach (var target in targets.Take(MaxManagerTargets))
        {
            if (!Guid.TryParse(target, out var managerFlowId))
            {
                firstFailure ??= VoiceManagerRegistryStatus.InvalidTarget;
                failedTarget ??= target;
                continue;
            }

            if (managerFlowId == rootFlowId)
            {
                firstFailure ??= VoiceManagerRegistryStatus.Self;
                failedTarget ??= target;
                continue;
            }

            if (!visited.Add(managerFlowId))
            {
                firstFailure ??= VoiceManagerRegistryStatus.Duplicate;
                failedTarget ??= target;
                continue;
            }

            candidates.Add((managerFlowId, target));
        }

        var versionsByFlowId = await LoadManagerVersionsAsync(
            unitOfWork,
            tenantId,
            candidates.Select(candidate => candidate.FlowId),
            isPublished: true,
            ignoreSpaceScope,
            cancellationToken);
        var unpublishedVersionsByFlowId = allowUnpublishedManagers
            ? await LoadManagerVersionsAsync(
                unitOfWork,
                tenantId,
                candidates
                    .Select(candidate => candidate.FlowId)
                    .Where(flowId => !versionsByFlowId.ContainsKey(flowId)),
                isPublished: false,
                ignoreSpaceScope,
                cancellationToken)
            : new();
        var levels = new List<VoiceManagerLevel>();

        foreach (var candidate in candidates)
        {
            if (!versionsByFlowId.TryGetValue(candidate.FlowId, out var managerVersion))
            {
                if (!allowUnpublishedManagers)
                {
                    firstFailure ??= VoiceManagerRegistryStatus.NotPublishedVoiceAgent;
                    failedTarget ??= candidate.Target;
                    continue;
                }

                var unpublishedVersion = unpublishedVersionsByFlowId.GetValueOrDefault(candidate.FlowId);
                var unpublishedLevel = await BuildManagerLevelAsync(
                    accessService,
                    userId,
                    unpublishedVersion);

                if (unpublishedLevel.Status != VoiceManagerLevelStatus.Ok)
                {
                    firstFailure ??= ToRegistryStatus(unpublishedLevel.Status);
                    failedTarget ??= candidate.Target;
                    continue;
                }

                levels.Add(unpublishedLevel);
                continue;
            }

            var level = await BuildManagerLevelAsync(accessService, userId, managerVersion);

            if (level.Status != VoiceManagerLevelStatus.Ok)
            {
                firstFailure ??= ToRegistryStatus(level.Status);
                failedTarget ??= candidate.Target;
                continue;
            }

            levels.Add(level);
        }

        return new VoiceManagerRegistry
        {
            Status = firstFailure ?? VoiceManagerRegistryStatus.Ok,
            FailedTarget = failedTarget,
            Levels = levels,
        };
    }

    private static async Task<Dictionary<Guid, FlowVersion>> LoadManagerVersionsAsync(
        IUnitOfWork unitOfWork,
        Guid tenantId,
        IEnumerable<Guid> managerFlowIds,
        bool isPublished,
        bool ignoreSpaceScope,
        CancellationToken cancellationToken)
    {
        var flowIds = managerFlowIds.ToList();
        if (flowIds.Count == 0)
            return new();

        IQueryable<FlowVersion> query = unitOfWork.FlowVersionRepo
            .GetByConditionAsync(w =>
                flowIds.Contains(w.FlowId) &&
                w.TenantId == tenantId &&
                w.IsPublished == isPublished &&
                !w.IsArchived)
            .Include(w => w.Flow);
        if (ignoreSpaceScope)
            query = query.IgnoreQueryFilters();

        var versions = await query
            .AsNoTracking()
            .ToListAsync(cancellationToken);

        return versions
            .GroupBy(version => version.FlowId)
            .ToDictionary(
                group => group.Key,
                group => group.OrderByDescending(version => version.VersionNumber).First());
    }

    private static VoiceManagerRegistryStatus ToRegistryStatus(VoiceManagerLevelStatus status) =>
        status switch
        {
            VoiceManagerLevelStatus.NoAccess => VoiceManagerRegistryStatus.NoAccess,
            VoiceManagerLevelStatus.NoVoiceNode => VoiceManagerRegistryStatus.NoVoiceNode,
            _ => VoiceManagerRegistryStatus.NotPublishedVoiceAgent,
        };

    private static async Task<VoiceManagerLevel> BuildManagerLevelAsync(
        IResourceUserAccessService accessService,
        Guid userId,
        FlowVersion? managerVersion)
    {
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

    /// <summary>
    /// Reads the ordered manager targets from a Voice AI node configuration. The
    /// array key wins when it yields a target; the legacy single-target key is a
    /// fallback, including when the array is empty.
    /// </summary>
    public static List<string> GetManagerTargets(JsonObject nodeConfig)
    {
        var targets = new List<string>();
        if (nodeConfig.TryGetPropertyValue(VoiceAgentGraphHelpers.ManagerAgentsKey, out var value))
        {
            if (value is JsonArray array)
            {
                foreach (var item in array)
                {
                    if (item is JsonValue entry && entry.TryGetValue<string>(out var id))
                        AddTarget(targets, id);
                }

                if (targets.Count > 0)
                    return targets;
            }
            else if (value is JsonValue legacyValue && legacyValue.TryGetValue<string>(out var text))
            {
                AddTarget(targets, text);
                if (targets.Count > 0)
                    return targets;
            }
        }

        AddTarget(targets, GetManagerTarget(nodeConfig));
        return targets;
    }

    /// <summary>Reads the legacy single manager target from a Voice AI node configuration.</summary>
    public static string? GetManagerTarget(JsonObject nodeConfig) =>
        nodeConfig.TryGetPropertyValue(VoiceAgentGraphHelpers.ManagerAgentKey, out var value)
        && value is JsonValue jsonValue
        && jsonValue.TryGetValue<string>(out var text)
        && !string.IsNullOrWhiteSpace(text)
            ? text.Trim()
            : null;

    /// <summary>
    /// Validates every loaded manager's engine and tenant-enabled models, naming the
    /// manager that would fail at call time.
    /// </summary>
    public static string? ValidateManagerLevels(
        IReadOnlyList<VoiceManagerLevel> levels,
        IEnumerable<(string Provider, string Model, string? Capability)> enabledModels)
    {
        var models = enabledModels.ToList();
        foreach (var level in levels)
        {
            var parsedFlow = VoiceAgentGraphHelpers.TryParseFlow(level.Version?.ReactFlowObject);

            if (VoiceAgentGraphHelpers.ValidateVoiceAgentEngine(parsedFlow) is string engineError)
                return DescribeManagerError(level, engineError);

            if (VoiceAgentGraphHelpers.ValidateVoiceAgentModelsEnabled(parsedFlow, models) is string modelError)
                return DescribeManagerError(level, modelError);
        }

        return null;
    }

    private static void AddTarget(List<string> targets, string? target)
    {
        var trimmed = target?.Trim();
        if (!string.IsNullOrEmpty(trimmed))
            targets.Add(trimmed);
    }

    private static string DescribeManagerError(VoiceManagerLevel level, string error)
    {
        var name = level.Version?.Flow?.Name;
        return $"Agent2Agent handover agent '{name ?? level.Version?.FlowId.ToString() ?? "unknown"}': {error}";
    }
}
