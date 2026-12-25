namespace WorkspaceAPIs.Features.VoiceSessions.Service;

/// <summary>Makes one best-effort transcript webhook delivery attempt for a finished voice call.</summary>
public interface IVoiceTranscriptWebhookDispatcher
{
    /// <summary>
    /// Sends one attempt with the flow's optional signing secret through llmpipeline, swallowing failures.
    /// Returns false only when the worker-bound voice conversation does not exist.
    /// </summary>
    Task<bool> DispatchAsync(
        Guid tenantId,
        Guid userId,
        Guid conversationId,
        CancellationToken cancellationToken = default);
}

/// <inheritdoc />
public sealed class VoiceTranscriptWebhookDispatcher : IVoiceTranscriptWebhookDispatcher
{
    private readonly IUnitOfWork _unitOfWork;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ILogger<VoiceTranscriptWebhookDispatcher> _logger;

    /// <summary>Initializes the transcript webhook dispatcher.</summary>
    public VoiceTranscriptWebhookDispatcher(
        IUnitOfWork unitOfWork,
        IHttpClientFactory httpClientFactory,
        EnvironmentConfig environmentConfig,
        ILogger<VoiceTranscriptWebhookDispatcher> logger)
    {
        _unitOfWork = unitOfWork;
        _httpClientFactory = httpClientFactory;
        _environmentConfig = environmentConfig;
        _logger = logger;
    }

    /// <inheritdoc />
    public async Task<bool> DispatchAsync(
        Guid tenantId,
        Guid userId,
        Guid conversationId,
        CancellationToken cancellationToken = default)
    {
        var conversation = await _unitOfWork.ConversationRepo
            .GetByConditionAsync(existing =>
                existing.Id == conversationId &&
                existing.TenantId == tenantId &&
                existing.UserId == userId &&
                existing.Channel == ConversationChannelEnum.Voice)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(existing => new { existing.FlowVersionId, existing.LastModifiedOn })
            .FirstOrDefaultAsync(cancellationToken);
        if (conversation is null)
            return false;
        if (conversation.FlowVersionId is null)
            return true;

        var flowVersion = await _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(version =>
                version.Id == conversation.FlowVersionId &&
                version.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(version => new
            {
                version.Id,
                version.FlowId,
                version.ReactFlowObject,
                FlowType = version.Flow.Type,
                FlowName = version.Flow.Name,
                FlowSpaceId = version.Flow.SpaceId,
            })
            .FirstOrDefaultAsync(cancellationToken);
        if (flowVersion is null || flowVersion.FlowType != FlowTypesEnum.VoiceAgent)
            return true;
        if (!VoiceAgentGraphHelpers.IsTranscriptWebhookEnabled(flowVersion.ReactFlowObject))
            return true;

        var webhookUrl = VoiceAgentGraphHelpers.GetTranscriptWebhookUrl(flowVersion.ReactFlowObject)?.Trim();
        if (string.IsNullOrWhiteSpace(webhookUrl))
            return true;

        var host = VoiceTranscriptWebhookHelpers.GetTargetHost(webhookUrl) ?? "<unknown>";
        if (VoiceAgentGraphHelpers.HasUnsupportedTranscriptWebhookSecret(flowVersion.ReactFlowObject))
        {
            _logger.LogWarning(
                "Transcript webhook skipped; stored signing secret is not plain text. ConversationId={ConversationId} TenantId={TenantId} Host={Host}",
                conversationId,
                tenantId,
                host);
            return true;
        }

        var mode = await ReadRecordedModeAsync(tenantId, conversationId, cancellationToken);
        var secret = VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(flowVersion.ReactFlowObject);

        var owner = await _unitOfWork.WorkspaceUserRepo
            .GetByConditionAsync(user =>
                user.Id == userId &&
                user.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(user => new { user.UserName })
            .FirstOrDefaultAsync(cancellationToken);
        if (owner is null || string.IsNullOrWhiteSpace(owner.UserName))
        {
            _logger.LogWarning(
                "Transcript webhook skipped; conversation owner not found. ConversationId={ConversationId} TenantId={TenantId} Host={Host}",
                conversationId,
                tenantId,
                host);
            return true;
        }

        var (jwt, _) = MachineAuthTokenHelper.CreateMachineJwt(
            _environmentConfig,
            tenantId,
            userId,
            owner.UserName,
            machineId: null);
        var endedAt = conversation.LastModifiedOn == default
            ? DateTimeOffset.UtcNow
            : conversation.LastModifiedOn;
        var payloadJson = VoiceTranscriptWebhookHelpers.BuildLlmPipelinePayloadJson(
            webhookUrl,
            secret,
            endedAt,
            flowVersion.FlowId,
            flowVersion.FlowName,
            flowVersion.Id,
            mode,
            conversationId);

        var endpoint = VoiceTranscriptWebhookHelpers.BuildWebhookEndpoint(
            _environmentConfig.LlmPipelineApiBaseUrl,
            conversationId);
        using var request = VoiceTranscriptWebhookHelpers.BuildWebhookRequest(
            endpoint,
            payloadJson,
            jwt,
            mode,
            flowVersion.FlowSpaceId);

        var httpClient = _httpClientFactory.CreateClient();
        httpClient.Timeout = TimeSpan.FromSeconds(30);
        try
        {
            using var response = await httpClient.SendAsync(request, cancellationToken);
            var status = (int)response.StatusCode;
            var result = response.IsSuccessStatusCode
                ? VoiceTranscriptWebhookHelpers.ParseWebhookResult(
                    await response.Content.ReadAsStringAsync(cancellationToken))
                : null;

            if (!response.IsSuccessStatusCode || result?.Delivered != true)
            {
                _logger.LogWarning(
                    "Transcript webhook delivery failed. ConversationId={ConversationId} TenantId={TenantId} Host={Host} Status={StatusCode} Outcome={Outcome} ErrorCode={ErrorCode}",
                    conversationId,
                    tenantId,
                    host,
                    status,
                    result?.Outcome,
                    VoiceTranscriptWebhookHelpers.GetDeliveryFailureCode(
                        response.IsSuccessStatusCode,
                        status,
                        result?.ErrorCode));
            }
        }
        catch (OperationCanceledException)
        {
            _logger.LogWarning(
                "Transcript webhook delivery timed out. ConversationId={ConversationId} TenantId={TenantId} Host={Host}",
                conversationId,
                tenantId,
                host);
        }
        catch (Exception exception)
        {
            _logger.LogWarning(
                "Transcript webhook delivery transport failed. ConversationId={ConversationId} TenantId={TenantId} Host={Host} Error={ErrorType}",
                conversationId,
                tenantId,
                host,
                exception.GetType().Name);
        }

        return true;
    }

    private async Task<string> ReadRecordedModeAsync(
        Guid tenantId,
        Guid conversationId,
        CancellationToken cancellationToken)
    {
        var messages = await _unitOfWork.ConversationMessageRepo
            .GetByConditionAsync(message =>
                message.ConversationId == conversationId &&
                message.TenantId == tenantId)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .OrderBy(message => message.CreatedOn)
            .Take(20)
            .ToListAsync(cancellationToken);
        var carrier = messages.FirstOrDefault(message => VoiceHistoryMetadata.IsInternal(message.Metadata));
        return VoiceHistoryMetadata.ReadMode(carrier?.Metadata) ?? VoiceHistoryMetadata.ModeLive;
    }
}
