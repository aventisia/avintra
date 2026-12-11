using WorkspaceAPIs.Features.VoiceSessions;
using WorkspaceAPIs.Features.VoiceSessions.DTOs;
using WorkspaceAPIs.Features.VoiceSessions.Service;
using WorkspaceAPIs.Features.VoiceTelephony.Service;
using WorkspaceAPIs.Features.VoiceWidget.DTOs;

namespace WorkspaceAPIs.Features.VoiceWidget.Service;

/// <summary>
/// Starts anonymous voice sessions for one agent-scoped widget API key.
/// </summary>
public interface IVoiceWidgetService
{
    /// <summary>Creates one widget session after the key, origin, and variable checks.</summary>
    Task<ServiceResponse<VoiceSessionDto>> CreateSessionAsync(
        ApiKey? apiKey,
        string? origin,
        IReadOnlyDictionary<string, string>? variables,
        CancellationToken cancellationToken = default);
}

/// <inheritdoc />
public sealed class VoiceWidgetService : IVoiceWidgetService
{
    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IVoiceSessionService _voiceSessionService;
    private readonly IVoiceCallRateLimiter _rateLimiter;
    private readonly EnvironmentConfig _environmentConfig;

    /// <summary>Initializes the widget session service.</summary>
    public VoiceWidgetService(
        IUnitOfWork unitOfWork,
        ICurrentTenantService currentTenantService,
        IVoiceSessionService voiceSessionService,
        IVoiceCallRateLimiter rateLimiter,
        EnvironmentConfig environmentConfig)
    {
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _voiceSessionService = voiceSessionService;
        _rateLimiter = rateLimiter;
        _environmentConfig = environmentConfig;
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<VoiceSessionDto>> CreateSessionAsync(
        ApiKey? apiKey,
        string? origin,
        IReadOnlyDictionary<string, string>? variables,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<VoiceSessionDto>.Create("Failed to create widget session.", 500);
        if (apiKey?.Permissions?.WidgetSession != true || !apiKey.FlowId.HasValue)
            return serviceResponse.Update("Widget key is not scoped to an agent.", 403);

        var tenantId = apiKey.TenantId;
        if (tenantId == Guid.Empty || tenantId != _currentTenantService.CurrentTenantId)
            return serviceResponse.Update("Widget key belongs to another tenant.", 403);

        var normalizedOrigin = ApiKeyHelpers.NormalizeOrigin(origin);
        if (normalizedOrigin is null || !apiKey.AllowedOrigins.Contains(normalizedOrigin))
            return serviceResponse.Update("This origin is not allowed for the widget key.", 403);

        var keyPartition = $"widget-key:{apiKey.Id}";
        var tenantPartition = $"widget-tenant:{tenantId}";
        if (!_rateLimiter.TryAcquire(
                keyPartition,
                _environmentConfig.VoiceWidgetSessionsPerKeyPerHour))
            return serviceResponse.Update("This widget has reached its session limit. Please try again later.", 429);
        if (!_rateLimiter.TryAcquire(
                tenantPartition,
                _environmentConfig.VoiceWidgetSessionsPerTenantPerHour))
        {
            _rateLimiter.Release(keyPartition);
            return serviceResponse.Update("This organization has reached its widget session limit. Please try again later.", 429);
        }

        void ReleaseReservation()
        {
            _rateLimiter.Release(keyPartition);
            _rateLimiter.Release(tenantPartition);
        }

        if (variables is not null &&
            VoiceSessionsHelpers.Serialize(variables).Length > VoiceSessionsHelpers.MaxPayloadLength)
        {
            ReleaseReservation();
            return serviceResponse.Update("Voice session variables are too large.", 422);
        }

        var flowVersion = await _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(version =>
                version.FlowId == apiKey.FlowId.Value &&
                version.TenantId == tenantId &&
                version.IsPublished &&
                !version.IsArchived)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .OrderByDescending(version => version.VersionNumber)
            .FirstOrDefaultAsync(cancellationToken);
        if (flowVersion is null)
        {
            ReleaseReservation();
            return serviceResponse.Update("The widget agent has no published version.", 409);
        }

        var nodeConfig = VoiceAgentGraphHelpers.GetVoiceAgentNodeConfig(
            VoiceAgentGraphHelpers.TryParseFlow(flowVersion.ReactFlowObject));
        if (nodeConfig is null)
        {
            ReleaseReservation();
            return serviceResponse.Update("The widget agent configuration was not found.", 422);
        }

        if (VoiceAgentGraphHelpers.ValidateVariableOverrides(nodeConfig, variables) is string variableError)
        {
            ReleaseReservation();
            return serviceResponse.Update(variableError, 422);
        }

        if (variables is { Count: > 0 })
        {
            var normalized = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (var pair in variables)
                normalized[pair.Key] = pair.Value;
            variables = normalized;
        }

        var sessionResponse = await _voiceSessionService.CreateChannelSessionAsync(
            tenantId,
            apiKey.CreatedByUserId,
            flowVersion.Id,
            variables,
            ConversationVoiceSourceEnum.Widget,
            cancellationToken);
        if (sessionResponse.StatusCode != 200 || sessionResponse.Data is null)
            ReleaseReservation();
        return sessionResponse;
    }
}
