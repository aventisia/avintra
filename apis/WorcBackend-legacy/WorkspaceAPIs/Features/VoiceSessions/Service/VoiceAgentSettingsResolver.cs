using ExecutorLibrary.Helpers;
using ExecutorLibrary.Models;
using WorkspaceAPIs.Features.VoiceSessions.DTOs;
using WorkspaceAPIs.Features.VoiceSessions.Helpers;

namespace WorkspaceAPIs.Features.VoiceSessions.Service;

/// <summary>Resolution mode for a VoiceAgent settings request.</summary>
public enum VoiceAgentSettingsMode
{
    /// <summary>Resolve the current draft for a test session.</summary>
    Test,

    /// <summary>Resolve the published agent for a live session.</summary>
    Live,
}

/// <summary>Outcome of resolving a VoiceAgent settings request.</summary>
public enum VoiceAgentSettingsResolutionStatus
{
    /// <summary>Settings were resolved.</summary>
    Success,

    /// <summary>The flow version does not exist or is not a VoiceAgent.</summary>
    NotFound,

    /// <summary>The caller cannot access the parent flow.</summary>
    Forbidden,

    /// <summary>The requested draft or published version is unavailable.</summary>
    Unavailable,

    /// <summary>The persisted graph cannot be used as a VoiceAgent.</summary>
    Invalid,
}

/// <summary>Typed result returned by the VoiceAgent settings resolver.</summary>
public sealed class VoiceAgentSettingsResolution
{
    /// <summary>The resolution status.</summary>
    public VoiceAgentSettingsResolutionStatus Status { get; init; }

    /// <summary>A safe user-facing explanation for the status.</summary>
    public string Message { get; init; } = string.Empty;

    /// <summary>The settings when resolution succeeds.</summary>
    public VoiceAgentSettingsDto? Settings { get; init; }

    /// <summary>Creates a successful resolution.</summary>
    public static VoiceAgentSettingsResolution Succeeded(VoiceAgentSettingsDto settings) => new()
    {
        Status = VoiceAgentSettingsResolutionStatus.Success,
        Message = "Voice agent settings resolved.",
        Settings = settings,
    };

    /// <summary>Creates a failed resolution.</summary>
    public static VoiceAgentSettingsResolution Failed(
        VoiceAgentSettingsResolutionStatus status,
        string message) => new()
        {
            Status = status,
            Message = message,
        };

    /// <summary>Maps the resolution status to the HTTP status returned to the caller.</summary>
    public int ToHttpStatusCode() => Status switch
    {
        VoiceAgentSettingsResolutionStatus.Success => 200,
        VoiceAgentSettingsResolutionStatus.NotFound => 404,
        VoiceAgentSettingsResolutionStatus.Forbidden => 403,
        VoiceAgentSettingsResolutionStatus.Unavailable => 409,
        _ => 422,
    };
}

/// <summary>Resolves VoiceAgent settings after tenant and resource access checks.</summary>
public interface IVoiceAgentSettingsResolver
{
    /// <summary>Resolves one VoiceAgent version for test or live use.</summary>
    Task<VoiceAgentSettingsResolution> ResolveAsync(
        Guid flowVersionId,
        VoiceAgentSettingsMode mode,
        IReadOnlyDictionary<string, string>? variableOverrides = null,
        CancellationToken cancellationToken = default);

    /// <summary>Resolves the published VoiceAgent version for one anonymous channel owner.</summary>
    Task<VoiceAgentSettingsResolution> ResolveAnonymousAsync(
        Guid tenantId,
        Guid ownerUserId,
        Guid flowVersionId,
        IReadOnlyDictionary<string, string>? variableOverrides = null,
        CancellationToken cancellationToken = default);
}

/// <inheritdoc />
public sealed class VoiceAgentSettingsResolver : IVoiceAgentSettingsResolver
{
    private readonly IUnitOfWork _unitOfWork;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly ITenantModelProviderService _tenantModelProviderService;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly TenantDbContext _tenantDbContext;
    private readonly Guid _userId;

    /// <summary>Initializes the VoiceAgent settings resolver.</summary>
    public VoiceAgentSettingsResolver(
        IUnitOfWork unitOfWork,
        IResourceUserAccessService resourceUserAccessService,
        ITenantModelProviderService tenantModelProviderService,
        ICurrentTenantService currentTenantService,
        TenantDbContext tenantDbContext,
        IHttpContextAccessor httpContextAccessor)
    {
        _unitOfWork = unitOfWork;
        _resourceUserAccessService = resourceUserAccessService;
        _tenantModelProviderService = tenantModelProviderService;
        _currentTenantService = currentTenantService;
        _tenantDbContext = tenantDbContext;
        _userId = Guid.TryParse(
            httpContextAccessor.HttpContext?.User?.FindFirstValue("uid"),
            out var userId)
            ? userId
            : Guid.Empty;
    }

    /// <inheritdoc />
    public Task<VoiceAgentSettingsResolution> ResolveAsync(
        Guid flowVersionId,
        VoiceAgentSettingsMode mode,
        IReadOnlyDictionary<string, string>? variableOverrides = null,
        CancellationToken cancellationToken = default) =>
        ResolveCoreAsync(
            _currentTenantService.CurrentTenantId,
            _userId,
            flowVersionId,
            mode,
            requireAccess: true,
            ignoreSpaceScope: false,
            variableOverrides,
            cancellationToken);

    /// <inheritdoc />
    public Task<VoiceAgentSettingsResolution> ResolveAnonymousAsync(
        Guid tenantId,
        Guid ownerUserId,
        Guid flowVersionId,
        IReadOnlyDictionary<string, string>? variableOverrides = null,
        CancellationToken cancellationToken = default) =>
        ResolveCoreAsync(
            tenantId,
            ownerUserId,
            flowVersionId,
            VoiceAgentSettingsMode.Live,
            requireAccess: false,
            ignoreSpaceScope: true,
            variableOverrides,
            cancellationToken);

    private async Task<VoiceAgentSettingsResolution> ResolveCoreAsync(
        Guid tenantId,
        Guid userId,
        Guid flowVersionId,
        VoiceAgentSettingsMode mode,
        bool requireAccess,
        bool ignoreSpaceScope,
        IReadOnlyDictionary<string, string>? variableOverrides,
        CancellationToken cancellationToken)
    {
        IQueryable<Entities.FlowVersion> flowVersionQuery = _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(w =>
                w.Id == flowVersionId &&
                w.TenantId == tenantId)
            .Include(w => w.Flow);
        if (ignoreSpaceScope)
            flowVersionQuery = flowVersionQuery.IgnoreQueryFilters();
        var flowVersion = await flowVersionQuery
            .AsNoTracking()
            .SingleOrDefaultAsync(cancellationToken);

        if (flowVersion?.Flow is null || flowVersion.Flow.Type != FlowTypesEnum.VoiceAgent)
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.NotFound,
                "Voice agent flow version was not found.");
        }

        if (mode == VoiceAgentSettingsMode.Live && (!flowVersion.IsPublished || flowVersion.IsArchived))
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.Unavailable,
                "Voice agent is not published or is archived.");
        }

        if (mode == VoiceAgentSettingsMode.Live && await HasNewerPublishedVersionAsync(
                flowVersion,
                ignoreSpaceScope,
                cancellationToken))
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.Unavailable,
                "A newer version of this voice agent is published. Use the latest version.");
        }

        if (mode == VoiceAgentSettingsMode.Test && (flowVersion.IsPublished || flowVersion.IsArchived))
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.Unavailable,
                flowVersion.IsArchived
                    ? "Voice agent draft is archived."
                    : "Published voice agents cannot be tested. Open a draft version.");
        }

        if (requireAccess)
        {
            var (hasAccess, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                userId,
                flowVersion.FlowId,
                ResourceTypeEnum.Flow,
                flowVersion.Flow.CreatedByUserId,
                flowVersion.Flow.IsTenantWideAccess,
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.Edit,
                ResourceAccessTypeEnum.View);

            if (!hasAccess)
            {
                return VoiceAgentSettingsResolution.Failed(
                    VoiceAgentSettingsResolutionStatus.Forbidden,
                    "You do not have access to this voice agent.");
            }
        }

        var parsedFlow = VoiceAgentGraphHelpers.TryParseFlow(flowVersion.ReactFlowObject);
        if (parsedFlow is null)
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.Invalid,
                "Voice agent graph is invalid.");
        }

        var nodeConfig = VoiceAgentGraphHelpers.GetVoiceAgentNodeConfig(parsedFlow);
        if (nodeConfig is null)
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.NotFound,
                "Voice agent configuration was not found.");
        }

        if (VoiceAgentGraphHelpers.ValidateVariableOverrides(nodeConfig, variableOverrides) is string variableError)
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.Invalid,
                variableError);
        }

        if (VoiceAgentGraphHelpers.ValidateVoiceAgentGraph(parsedFlow) is string graphError)
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.Invalid,
                graphError);
        }

        if (VoiceAgentGraphHelpers.ValidateVoiceAgentConversation(parsedFlow) is string conversationError)
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.Invalid,
                conversationError);
        }

        if (VoiceAgentGraphHelpers.ValidateVoiceAgentEngine(parsedFlow) is string engineError)
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.Invalid,
                engineError);
        }

        if (mode == VoiceAgentSettingsMode.Live && await GetDisabledModelErrorAsync(parsedFlow) is string modelError)
        {
            return VoiceAgentSettingsResolution.Failed(
                VoiceAgentSettingsResolutionStatus.Unavailable,
                modelError);
        }

        var callRecordingEnabled = nodeConfig[VoiceAgentGraphHelpers.CallRecordingKey] is JsonValue callRecordingValue
            && callRecordingValue.TryGetValue<bool>(out var callRecordingFlag)
            && callRecordingFlag;
        var tenantContainer = callRecordingEnabled
            ? await VoiceRecordingHelpers.GetTenantContainerNameAsync(
                _tenantDbContext,
                tenantId)
            : null;

        var managerChain = await ResolveManagerChainAsync(
            flowVersion.FlowId,
            nodeConfig,
            userId,
            tenantId,
            ignoreSpaceScope,
            cancellationToken);
        var tenantSipDomain = await ResolveTenantSipDomainAsync(tenantId, ignoreSpaceScope, cancellationToken);

        return VoiceAgentSettingsResolution.Succeeded(VoiceAgentSettingsFactory.Create(
            flowVersion.Id,
            flowVersion.FlowId,
            flowVersion.Flow.Name,
            nodeConfig,
            tenantContainer ?? string.Empty,
            tenantSipDomain,
            managerChain,
            variableOverrides));
    }

    private async Task<string> ResolveTenantSipDomainAsync(
        Guid tenantId,
        bool ignoreSpaceScope,
        CancellationToken cancellationToken)
    {
        var query = _unitOfWork.TenantTelephonySettingRepo
            .GetByConditionAsync(existing => existing.TenantId == tenantId);
        if (ignoreSpaceScope)
            query = query.IgnoreQueryFilters();
        var setting = await query
            .AsNoTracking()
            .FirstOrDefaultAsync(cancellationToken);
        return setting?.SipDomain?.Trim() ?? string.Empty;
    }

    // IMPORTANT NOTE: an unreadable target (legacy free text, archived manager, lost
    // access) only disables delegation; it must never fail the call itself.
    private async Task<List<VoiceManagerAgentSettingsDto>> ResolveManagerChainAsync(
        Guid flowId,
        JsonObject nodeConfig,
        Guid userId,
        Guid tenantId,
        bool ignoreSpaceScope,
        CancellationToken cancellationToken)
    {
        var chain = new List<VoiceManagerAgentSettingsDto>();
        var visited = new HashSet<Guid> { flowId };
        var target = VoiceAgentManagerChainHelpers.GetManagerTarget(nodeConfig);

        while (chain.Count < 2 && Guid.TryParse(target, out var managerFlowId))
        {
            if (!visited.Add(managerFlowId))
                break;

            var level = await VoiceAgentManagerChainHelpers.LoadManagerLevelAsync(
                _unitOfWork,
                _resourceUserAccessService,
                userId,
                tenantId,
                managerFlowId,
                ignoreSpaceScope,
                cancellationToken);

            if (level.Status != VoiceManagerLevelStatus.Ok
                || level.Version is null
                || level.NodeConfig is null)
                break;

            chain.Add(VoiceAgentSettingsFactory.CreateManager(
                level.Version.Id,
                level.Version.FlowId,
                level.Version.Flow.Name,
                level.NodeConfig));

            target = VoiceAgentManagerChainHelpers.GetManagerTarget(level.NodeConfig);
        }

        return chain;
    }

    private Task<bool> HasNewerPublishedVersionAsync(
        Entities.FlowVersion flowVersion,
        bool ignoreSpaceScope,
        CancellationToken cancellationToken)
    {
        var query = _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(newer =>
                newer.FlowId == flowVersion.FlowId &&
                newer.TenantId == flowVersion.TenantId &&
                newer.IsPublished &&
                !newer.IsArchived &&
                newer.VersionNumber > flowVersion.VersionNumber);
        if (ignoreSpaceScope)
            query = query.IgnoreQueryFilters();
        return query.AnyAsync(cancellationToken);
    }

    private async Task<string?> GetDisabledModelErrorAsync(ReactFlowDataModel parsedFlow)
    {
        var enabledModels = await _tenantModelProviderService.GetEnabledModelsAsync(null, null);
        if (enabledModels.Data is null)
            return "Voice agent model configuration could not be verified. Please try again.";

        return VoiceAgentGraphHelpers.ValidateVoiceAgentModelsEnabled(
            parsedFlow,
            enabledModels.Data.Select(model => (
                Provider: model.ProviderType.ToString(),
                Model: model.ModelId,
                Capability: model.Capability?.ToString())));
    }
}
