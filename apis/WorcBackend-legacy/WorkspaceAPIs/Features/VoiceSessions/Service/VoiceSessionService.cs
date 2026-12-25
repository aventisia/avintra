using System.Diagnostics;
using JsonSerializer = System.Text.Json.JsonSerializer;
using WorkspaceAPIs.Features.VoiceSessions.DTOs;
using WorkspaceAPIs.Features.VoiceSessions.Helpers;

namespace WorkspaceAPIs.Features.VoiceSessions.Service;

/// <summary>
/// Bootstraps one caller-bound LiveKit session through llmpipeline.
/// </summary>
public interface IVoiceSessionService
{
    /// <summary>
    /// Creates the voice conversation and the LiveKit room with its caller token.
    /// </summary>
    Task<ServiceResponse<VoiceSessionDto>> CreateSessionAsync(
        VoiceSessionRequestDto voiceSessionRequestDto,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Creates one anonymous channel session owned by a workspace user.
    /// </summary>
    Task<ServiceResponse<VoiceSessionDto>> CreateChannelSessionAsync(
        Guid tenantId,
        Guid ownerUserId,
        Guid flowVersionId,
        IReadOnlyDictionary<string, string>? variables,
        ConversationVoiceSourceEnum voiceSource,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Returns a short-lived download URL for one of the caller's voice recordings, or any same-tenant voice recording for an operations manager, or no data when there is none.
    /// </summary>
    Task<ServiceResponse<VoiceRecordingDto>> GetRecordingAsync(
        Guid conversationId,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Marks the caller's active voice conversation ended so it stops counting against the session cap.
    /// </summary>
    Task<ServiceResponse<bool>> EndSessionAsync(
        Guid conversationId,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Retrieves one caller-owned voice conversation with its history envelope.
    /// </summary>
    Task<ServiceResponse<VoiceConversationHistoryDto>> GetHistoryAsync(
        Guid conversationId,
        CancellationToken cancellationToken = default);

    /// <summary>
    /// Triggers one best-effort transcript webhook delivery for a worker-bound voice conversation at session end.
    /// </summary>
    Task<ServiceResponse<bool>> DispatchTranscriptWebhookAsync(
        Guid conversationId,
        CancellationToken cancellationToken = default);
}

/// <inheritdoc />
public sealed class VoiceSessionService : IVoiceSessionService
{
    private const int RecordingUrlLifetimeMinutes = 5;
    private const int MaxHistoryMessages = 1000;
    private static readonly TimeSpan VoiceSessionFreshness = TimeSpan.FromMinutes(3);
    private static readonly TimeSpan PipelineSessionTimeout = TimeSpan.FromSeconds(15);
    private static readonly JsonSerializerOptions PipelineJsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
    };

    private readonly IUnitOfWork _unitOfWork;
    private readonly IVoiceAgentSettingsResolver _settingsResolver;
    private readonly IVoiceTranscriptWebhookDispatcher _transcriptWebhookDispatcher;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly TenantDbContext _tenantDbContext;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly IServiceProvider _serviceProvider;
    private readonly ILogger<VoiceSessionService> _logger;
    private readonly int _maxActiveVoiceSessionsPerUser;
    private readonly int _maxActiveVoiceSessionsPerTenant;
    private readonly Guid _userId;
    private readonly IUserManagementGuardService _userManagementGuardService;
    private readonly string _accessToken;

    /// <summary>Initializes the voice session bootstrap.</summary>
    public VoiceSessionService(
        IUnitOfWork unitOfWork,
        IVoiceAgentSettingsResolver settingsResolver,
        IVoiceTranscriptWebhookDispatcher transcriptWebhookDispatcher,
        ICurrentTenantService currentTenantService,
        TenantDbContext tenantDbContext,
        EnvironmentConfig environmentConfig,
        IHttpClientFactory httpClientFactory,
        IServiceProvider serviceProvider,
        ILogger<VoiceSessionService> logger,
        IUserManagementGuardService userManagementGuardService,
        IHttpContextAccessor httpContextAccessor)
    {
        _unitOfWork = unitOfWork;
        _settingsResolver = settingsResolver;
        _transcriptWebhookDispatcher = transcriptWebhookDispatcher;
        _currentTenantService = currentTenantService;
        _tenantDbContext = tenantDbContext;
        _environmentConfig = environmentConfig;
        _httpClientFactory = httpClientFactory;
        _serviceProvider = serviceProvider;
        _logger = logger;
        _maxActiveVoiceSessionsPerUser = Math.Max(1, environmentConfig.MaxActiveVoiceSessionsPerUser);
        _maxActiveVoiceSessionsPerTenant = Math.Max(1, environmentConfig.MaxActiveVoiceSessionsPerTenant);
        _userId = Guid.TryParse(
            httpContextAccessor.HttpContext?.User?.FindFirstValue("uid"),
            out var userId)
            ? userId
            : Guid.Empty;
        _userManagementGuardService = userManagementGuardService;
        _accessToken = GetJwtOfRequestUtil.GetJwtOfRequest(httpContextAccessor.HttpContext) ?? string.Empty;
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<VoiceSessionDto>> CreateSessionAsync(
        VoiceSessionRequestDto voiceSessionRequestDto,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<VoiceSessionDto>.Create("Failed to create voice session.", 500);

        if (!Enum.TryParse<VoiceAgentSettingsMode>(voiceSessionRequestDto.Mode, true, out var mode))
            return serviceResponse.Update("Voice session mode must be 'test' or 'live'.", 422);

        var stopwatch = Stopwatch.StartNew();
        var resolution = await _settingsResolver.ResolveAsync(
            voiceSessionRequestDto.FlowVersionId,
            mode,
            cancellationToken: cancellationToken);
        var settingsMs = stopwatch.ElapsedMilliseconds;

        var settings = resolution.Settings;
        if (resolution.Status != VoiceAgentSettingsResolutionStatus.Success || settings is null)
            return serviceResponse.Update(resolution.Message, resolution.ToHttpStatusCode());

        var recordingEnabled = settings.CallRecording;
        if (recordingEnabled)
            recordingEnabled = await EnsureRecordingContainerAsync(settings.TenantContainer);

        var conversation = CreateVoiceConversation(voiceSessionRequestDto.FlowVersionId);
        var freshAfter = DateTimeOffset.UtcNow - VoiceSessionFreshness;
        var tenantId = _currentTenantService.CurrentTenantId;
        string? limitMessage = null;
        var saved = true;

        await _unitOfWork.ExecuteInTransactionAsync(async () =>
        {
            // IMPORTANT NOTE: the lock serializes simultaneous starts in one tenant,
            // so two starts cannot pass a cap before either row exists.
            await _unitOfWork.AcquireAdvisoryLockAsync($"voice-session-tenant:{tenantId}");
            // IMPORTANT NOTE: the caps span every space, so the query drops the
            // DbContext space filter and must restate tenant isolation itself.
            var activeUserIds = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(active =>
                    active.TenantId == tenantId &&
                    active.Channel == ConversationChannelEnum.Voice &&
                    active.Status == ConversationStatusEnum.Active &&
                    active.LastModifiedOn >= freshAfter)
                .IgnoreQueryFilters()
                .Select(active => active.UserId)
                .ToListAsync();
            if (activeUserIds.Count(userId => userId == _userId) >= _maxActiveVoiceSessionsPerUser)
                limitMessage = "You already have the maximum number of active voice sessions.";
            else if (activeUserIds.Count >= _maxActiveVoiceSessionsPerTenant)
                limitMessage = "Your organization already has the maximum number of active voice sessions.";
            if (limitMessage is not null)
                return;

            await _unitOfWork.ConversationRepo.InsertAsync(conversation);
            var historyConfig = VoiceHistoryConfigMapper.FromSettings(settings);
            var historyMetadata = VoiceHistoryMetadata.BuildSessionMetadata(
                mode == VoiceAgentSettingsMode.Test ? VoiceHistoryMetadata.ModeTest : VoiceHistoryMetadata.ModeLive,
                VoiceHistoryConfigMapper.ToConfigObject(historyConfig));
            await _unitOfWork.ConversationMessageRepo.InsertAsync(new ConversationMessage
            {
                Id = Guid.NewGuid(),
                TenantId = conversation.TenantId,
                ConversationId = conversation.Id,
                Role = ConversationMessageSenderEnum.System,
                Content = string.Empty,
                Metadata = historyMetadata,
                CreatedOn = DateTimeOffset.UtcNow,
            });
            saved = await _unitOfWork.SaveAsync();
        });

        if (limitMessage is not null)
            return serviceResponse.Update(limitMessage, 429);

        if (!saved)
        {
            _logger.LogError("Failed to persist voice conversation for user {UserId}.", _userId);
            return serviceResponse.Update("Failed to create voice session.", 500);
        }

        var dbMs = stopwatch.ElapsedMilliseconds - settingsMs;
        VoiceSessionDto? session;
        var timedOut = false;
        try
        {
            session = await RequestPipelineSessionAsync(
                settings,
                conversation.Id,
                mode,
                recordingEnabled,
                cancellationToken: cancellationToken);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            // IMPORTANT NOTE: the row is already committed, so a cancelled create must not
            // keep counting against the call caps as a live call.
            conversation.Status = ConversationStatusEnum.Failed;
            if (!await _unitOfWork.SaveAsync())
                _logger.LogError("Failed to persist cancelled voice conversation for user {UserId}.", _userId);
            throw;
        }
        catch (OperationCanceledException exception)
        {
            _logger.LogError(exception, "Voice session bootstrap timed out for user {UserId}.", _userId);
            session = null;
            timedOut = true;
        }
        catch (Exception exception)
        {
            _logger.LogError(exception, "Voice session bootstrap request failed for user {UserId}.", _userId);
            session = null;
        }

        _logger.LogInformation(
            "[voice-timing] workspace session user={UserId} settings_ms={SettingsMs} db_ms={DbMs} pipeline_ms={PipelineMs} total_ms={TotalMs}",
            _userId,
            settingsMs,
            dbMs,
            stopwatch.ElapsedMilliseconds - settingsMs - dbMs,
            stopwatch.ElapsedMilliseconds);

        if (session is null)
        {
            conversation.Status = ConversationStatusEnum.Failed;
            if (!await _unitOfWork.SaveAsync())
                _logger.LogError("Failed to persist failed voice conversation for user {UserId}.", _userId);
            return timedOut
                ? serviceResponse.Update("The voice service did not respond. Please try again.", 504)
                : serviceResponse.Update("Voice session could not be started.", 502);
        }

        return serviceResponse.Update("Voice session created.", 200, session);
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<VoiceSessionDto>> CreateChannelSessionAsync(
        Guid tenantId,
        Guid ownerUserId,
        Guid flowVersionId,
        IReadOnlyDictionary<string, string>? variables,
        ConversationVoiceSourceEnum voiceSource,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<VoiceSessionDto>.Create("Failed to create voice session.", 500);
        if (tenantId == Guid.Empty || ownerUserId == Guid.Empty || flowVersionId == Guid.Empty)
            return serviceResponse.Update("Voice session channel was not resolved.", 400);

        // IMPORTANT NOTE: a public channel has no request JWT, so the tenant and space are
        // pinned here before any repository touches the shared DbContext.
        _currentTenantService.CurrentTenantId = tenantId;
        _currentTenantService.CurrentSpaceId = Guid.Empty;

        var resolution = await _settingsResolver.ResolveAnonymousAsync(
            tenantId,
            ownerUserId,
            flowVersionId,
            variables,
            cancellationToken);
        var settings = resolution.Settings;
        if (resolution.Status != VoiceAgentSettingsResolutionStatus.Success || settings is null)
            return serviceResponse.Update(resolution.Message, resolution.ToHttpStatusCode());

        var recordingEnabled = settings.CallRecording;
        if (recordingEnabled)
            recordingEnabled = await EnsureRecordingContainerAsync(settings.TenantContainer);

        var conversation = CreateVoiceConversation(
            flowVersionId,
            tenantId,
            ownerUserId,
            voiceSource,
            spaceId: null);
        var freshAfter = DateTimeOffset.UtcNow - VoiceSessionFreshness;
        string? limitMessage = null;
        var saved = true;

        await _unitOfWork.ExecuteInTransactionAsync(async () =>
        {
            await _unitOfWork.AcquireAdvisoryLockAsync($"voice-session-tenant:{tenantId}");
            var activeCount = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(active =>
                    active.TenantId == tenantId &&
                    active.Channel == ConversationChannelEnum.Voice &&
                    active.Status == ConversationStatusEnum.Active &&
                    active.LastModifiedOn >= freshAfter)
                .IgnoreQueryFilters()
                .CountAsync();
            if (activeCount >= _maxActiveVoiceSessionsPerTenant)
                limitMessage = "This organization already has the maximum number of active voice sessions.";
            if (limitMessage is not null)
                return;

            await _unitOfWork.ConversationRepo.InsertAsync(conversation);
            var historyConfig = VoiceHistoryConfigMapper.FromSettings(settings);
            var historyMetadata = VoiceHistoryMetadata.BuildSessionMetadata(
                VoiceHistoryMetadata.ModeLive,
                VoiceHistoryConfigMapper.ToConfigObject(historyConfig));
            await _unitOfWork.ConversationMessageRepo.InsertAsync(new ConversationMessage
            {
                Id = Guid.NewGuid(),
                TenantId = conversation.TenantId,
                ConversationId = conversation.Id,
                Role = ConversationMessageSenderEnum.System,
                Content = string.Empty,
                Metadata = historyMetadata,
                CreatedOn = DateTimeOffset.UtcNow,
            });
            saved = await _unitOfWork.SaveAsync();
        });

        if (limitMessage is not null)
            return serviceResponse.Update(limitMessage, 429);

        if (!saved)
        {
            _logger.LogError("Failed to persist channel voice conversation for tenant {TenantId}.", tenantId);
            return serviceResponse.Update("Failed to create voice session.", 500);
        }

        VoiceSessionDto? session;
        try
        {
            session = await RequestPipelineSessionAsync(
                settings,
                conversation.Id,
                VoiceAgentSettingsMode.Live,
                recordingEnabled,
                cancellationToken,
                variables,
                tenantId,
                ownerUserId,
                voiceSource);
        }
        catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
        {
            conversation.Status = ConversationStatusEnum.Failed;
            if (!await _unitOfWork.SaveAsync())
                _logger.LogError("Failed to persist cancelled channel conversation for tenant {TenantId}.", tenantId);
            throw;
        }
        catch (Exception exception)
        {
            _logger.LogError(exception, "Channel voice session bootstrap failed for tenant {TenantId}.", tenantId);
            session = null;
        }

        if (session is null)
        {
            conversation.Status = ConversationStatusEnum.Failed;
            if (!await _unitOfWork.SaveAsync())
                _logger.LogError("Failed to persist failed channel conversation for tenant {TenantId}.", tenantId);
            return serviceResponse.Update("Voice session could not be started.", 502);
        }

        return serviceResponse.Update("Voice session created.", 200, session);
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<VoiceRecordingDto>> GetRecordingAsync(
        Guid conversationId,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<VoiceRecordingDto>.Create("Failed to get voice recording.", 500);
        var tenantId = _currentTenantService.CurrentTenantId;
        var conversation = await _unitOfWork.ConversationRepo
            .GetByConditionAsync(existing =>
                existing.Id == conversationId &&
                existing.TenantId == tenantId &&
                (_userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()) || existing.UserId == _userId) &&
                existing.Channel == ConversationChannelEnum.Voice)
            .IgnoreQueryFilters()
            .FirstOrDefaultAsync(cancellationToken);

        if (conversation is null)
            return serviceResponse.Update("Voice recording not found.", 200);

        var containerName = await VoiceRecordingHelpers.GetTenantContainerNameAsync(
            _tenantDbContext,
            tenantId,
            cancellationToken);

        try
        {
            var audioConsent = await VoiceRecordingHelpers.ReadConsentDecisionAsync(
                BlobStorage,
                containerName,
                conversationId,
                VoiceRecordingHelpers.AudioRecordingPurpose,
                cancellationToken);
            if (audioConsent is not null && audioConsent != VoiceRecordingHelpers.ConsentGranted)
                return serviceResponse.Update("Voice recording not found.", 200);

            // IMPORTANT NOTE: the storage client is resolved lazily because its
            // constructor throws when no Azure connection string is configured.
            var recording = await VoiceRecordingHelpers.FindRecordingAsync(
                BlobStorage,
                containerName,
                tenantId,
                conversationId);
            if (recording is null)
                return serviceResponse.Update("Voice recording not found.", 200);

            var metadata = await VoiceRecordingHelpers.ReadRecordingMetadataAsync(
                BlobStorage,
                containerName,
                tenantId,
                conversationId,
                cancellationToken);
            if (metadata.Status is null &&
                await IsRecordingRedactionRequiredAsync(conversation.FlowVersionId, tenantId, cancellationToken))
                return serviceResponse.Update("Voice recording cannot be played because its redaction was not confirmed.", 409);

            var status = metadata.Status?.Trim().ToLowerInvariant()
                ?? VoiceRecordingHelpers.RecordingStatusNotRequired;
            if (status is not (VoiceRecordingHelpers.RecordingStatusRedacted
                or VoiceRecordingHelpers.RecordingStatusNotRequired))
            {
                return serviceResponse.Update(
                    status == VoiceRecordingHelpers.RecordingStatusFailed
                        ? "Voice recording redaction failed."
                        : "Voice recording is still being processed.",
                    409);
            }

            var url = BlobStorage.GenerateSasToken(
                recording.Value.ContainerName,
                recording.Value.BlobName,
                RecordingUrlLifetimeMinutes);
            if (string.IsNullOrWhiteSpace(url))
                return serviceResponse;

            return serviceResponse.Update(
                "Voice recording retrieved.",
                200,
                new VoiceRecordingDto
                {
                    Url = url,
                    ExpiresIn = RecordingUrlLifetimeMinutes * 60,
                    Status = status,
                    StartedAt = metadata.StartedAt,
                });
        }
        catch (Exception exception)
        {
            _logger.LogError(exception, "Failed to read voice recording for conversation {ConversationId}.", conversationId);
            return serviceResponse;
        }
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<bool>> EndSessionAsync(
        Guid conversationId,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to end voice session.", 500);
        var tenantId = _currentTenantService.CurrentTenantId;

        // IMPORTANT NOTE: the worker heartbeats this row while the call is live, so a
        // read-then-save write races its xmin token; ending is a blind, idempotent write.
        await _unitOfWork.ConversationRepo
            .GetByConditionAsync(existing =>
                existing.Id == conversationId &&
                existing.TenantId == tenantId &&
                existing.UserId == _userId &&
                existing.Channel == ConversationChannelEnum.Voice &&
                existing.Status == ConversationStatusEnum.Active)
            .IgnoreQueryFilters()
            .ExecuteUpdateAsync(
                setters => setters
                    .SetProperty(existing => existing.Status, ConversationStatusEnum.Completed)
                    .SetProperty(existing => existing.LastModifiedOn, DateTimeOffset.UtcNow),
                cancellationToken);

        return serviceResponse.Update("Voice session ended.", 200, true);
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<VoiceConversationHistoryDto>> GetHistoryAsync(
        Guid conversationId,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<VoiceConversationHistoryDto>.Create("Failed to get voice history.", 500);
        var tenantId = _currentTenantService.CurrentTenantId;

        var conversation = await _unitOfWork.ConversationRepo
            .GetByConditionAsync(existing =>
                existing.Id == conversationId &&
                existing.TenantId == tenantId &&
                existing.UserId == _userId &&
                existing.Channel == ConversationChannelEnum.Voice)
            .IgnoreQueryFilters()
            .FirstOrDefaultAsync(cancellationToken);

        if (conversation is null)
            return serviceResponse.Update("Voice conversation not found.", 404);

        // IMPORTANT NOTE: a voice call appends one row per turn, so the history read is capped instead of including every row.
        var messages = await _unitOfWork.ConversationMessageRepo
            .GetByConditionAsync(message =>
                message.ConversationId == conversationId &&
                message.TenantId == tenantId)
            .IgnoreQueryFilters()
            .OrderBy(message => message.CreatedOn)
            .Take(MaxHistoryMessages)
            .ToListAsync(cancellationToken);

        var carrier = messages.FirstOrDefault(message => VoiceHistoryMetadata.IsInternal(message.Metadata));
        VoiceHistorySessionDto? session = VoiceHistoryConfigMapper.FromCarrier(carrier?.Metadata);

        var visibleMessages = ConversationRedactionHelpers.Visible(messages)
            .Select(message => new ConversationMessageDto
            {
                Id = message.Id,
                ConversationId = conversation.Id,
                FlowVersionId = conversation.FlowVersionId ?? Guid.Empty,
                Content = message.Content,
                Role = message.Role,
                Metadata = message.Metadata,
                CreatedOn = message.CreatedOn,
            })
            .ToList();

        return serviceResponse.Update("Voice history retrieved.", 200, new VoiceConversationHistoryDto
        {
            Conversation = new VoiceConversationHistoryConversationDto
            {
                Id = conversation.Id,
                FlowVersionId = conversation.FlowVersionId,
                Channel = conversation.Channel.ToString(),
                VoiceSource = conversation.VoiceSource.ToString(),
                Status = conversation.Status.ToString(),
                CreatedOn = conversation.CreatedOn,
                LastModifiedOn = conversation.LastModifiedOn,
                UserId = conversation.UserId,
            },
            Session = session,
            End = VoiceHistoryConfigMapper.ReadEnd(carrier?.Metadata),
            Analysis = VoiceHistoryConfigMapper.ReadAnalysis(carrier?.Metadata),
            Messages = visibleMessages,
        });
    }

    /// <inheritdoc />
    public async Task<ServiceResponse<bool>> DispatchTranscriptWebhookAsync(
        Guid conversationId,
        CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to dispatch transcript webhook.", 500);
        var tenantId = _currentTenantService.CurrentTenantId;
        try
        {
            // IMPORTANT NOTE: the worker waits only a few seconds for this signal, so the
            // single outbound attempt must not be cancelled when that request disconnects.
            var found = await _transcriptWebhookDispatcher.DispatchAsync(
                tenantId,
                _userId,
                conversationId,
                CancellationToken.None);
            if (!found)
                return serviceResponse.Update("Voice conversation not found.", 404);
        }
        catch (Exception exception)
        {
            _logger.LogWarning(
                "Transcript webhook dispatch failed. ConversationId={ConversationId} TenantId={TenantId} Error={ErrorType}",
                conversationId,
                tenantId,
                exception.GetType().Name);
        }

        return serviceResponse.Update("Transcript webhook dispatched.", 200, true);
    }

    private Conversation CreateVoiceConversation(Guid flowVersionId)
    {
        var spaceId = _currentTenantService.CurrentSpaceId;
        return CreateVoiceConversation(
            flowVersionId,
            _currentTenantService.CurrentTenantId,
            _userId,
            ConversationVoiceSourceEnum.Studio,
            spaceId == Guid.Empty ? null : spaceId);
    }

    private static Conversation CreateVoiceConversation(
        Guid flowVersionId,
        Guid tenantId,
        Guid userId,
        ConversationVoiceSourceEnum voiceSource,
        Guid? spaceId) =>
        new()
        {
            Id = Guid.NewGuid(),
            TenantId = tenantId,
            SpaceId = spaceId,
            Status = ConversationStatusEnum.Active,
            Channel = ConversationChannelEnum.Voice,
            VoiceSource = voiceSource,
            FlowVersionId = flowVersionId,
            UserId = userId,
            CreatedByUserId = userId,
            LastModifiedByUserId = userId,
        };

    private async Task<VoiceSessionDto?> RequestPipelineSessionAsync(
        VoiceAgentSettingsDto settings,
        Guid conversationId,
        VoiceAgentSettingsMode mode,
        bool recordingEnabled,
        CancellationToken cancellationToken,
        IReadOnlyDictionary<string, string>? variables = null,
        Guid? tenantId = null,
        Guid? ownerUserId = null,
        ConversationVoiceSourceEnum voiceSource = ConversationVoiceSourceEnum.Studio)
    {
        var accessToken = _accessToken;
        if (string.IsNullOrWhiteSpace(accessToken))
        {
            accessToken = await CreateChannelAccessTokenAsync(tenantId, ownerUserId, cancellationToken);
            if (string.IsNullOrWhiteSpace(accessToken))
                return null;
        }

        var payload = new
        {
            flow_version_id = settings.FlowVersionId,
            flow_id = settings.FlowId,
            conversation_id = conversationId,
            mode = mode == VoiceAgentSettingsMode.Test ? "test" : "live",
            // IMPORTANT NOTE: this only enables the recording capability. The worker
            // starts recording after the caller grants consent, never on this flag alone.
            recording_enabled = recordingEnabled,
            // IMPORTANT NOTE: the pre-rename key, kept for one release so an older
            // llmpipeline still enables recording on an in-flight deploy.
            recording_consent = recordingEnabled,
            variables = variables ?? new Dictionary<string, string>(StringComparer.Ordinal),
            voice_source = voiceSource.ToString(),
        };
        using var content = new StringContent(
            JsonSerializer.Serialize(payload),
            Encoding.UTF8,
            "application/json");

        var httpClient = _httpClientFactory.CreateClient();
        httpClient.Timeout = PipelineSessionTimeout;
        httpClient.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
        httpClient.DefaultRequestHeaders.Add(
            "X-Env-Type",
            mode == VoiceAgentSettingsMode.Live ? "prod" : "dev");
        if (_currentTenantService.CurrentSpaceId != Guid.Empty)
            httpClient.DefaultRequestHeaders.Add("X-Space-Id", _currentTenantService.CurrentSpaceId.ToString());

        var endpoint = $"{_environmentConfig.LlmPipelineApiBaseUrl}/api/v2/voice/sessions";
        using var response = await httpClient.PostAsync(endpoint, content, cancellationToken);
        if (!response.IsSuccessStatusCode)
        {
            _logger.LogWarning(
                "Voice session bootstrap failed. status={StatusCode}",
                (int)response.StatusCode);
            return null;
        }

        var body = await response.Content.ReadAsStringAsync(cancellationToken);
        var session = JsonSerializer.Deserialize<LlmPipelineVoiceSession>(body, PipelineJsonOptions);

        if (session is null ||
            string.IsNullOrWhiteSpace(session.RoomName) ||
            string.IsNullOrWhiteSpace(session.ClientToken) ||
            !string.Equals(session.ConversationId, conversationId.ToString(), StringComparison.OrdinalIgnoreCase))
        {
            _logger.LogWarning("Voice session bootstrap returned an invalid response.");
            return null;
        }

        return new VoiceSessionDto
        {
            RoomName = session.RoomName,
            ServerUrl = session.ServerUrl,
            ClientToken = session.ClientToken,
            ExpiresIn = session.ExpiresIn,
            ConversationId = session.ConversationId,
            AgentName = session.AgentName,
            Agent = VoiceAgentSettingsFactory.CreateIdentity(settings, 0),
            Mode = session.Mode,
            NoiseCancellation = settings.NoiseCancellation,
            ToolCallCueUrl = settings.SoundEffects?.ToolCallCueUrl,
            AmbienceUrl = settings.SoundEffects?.AmbienceUrl,
        };
    }

    // IMPORTANT NOTE: an anonymous channel has no request JWT, so the owner user's
    // short-lived machine credential carries the identity llmpipeline verifies.
    private async Task<string?> CreateChannelAccessTokenAsync(
        Guid? tenantId,
        Guid? ownerUserId,
        CancellationToken cancellationToken)
    {
        if (tenantId is null || tenantId == Guid.Empty ||
            ownerUserId is null || ownerUserId == Guid.Empty)
            return null;

        var owner = await _unitOfWork.WorkspaceUserRepo
            .GetByConditionAsync(user =>
                user.Id == ownerUserId.Value &&
                user.TenantId == tenantId.Value)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .Select(user => new { user.UserName })
            .FirstOrDefaultAsync(cancellationToken);
        if (owner is null)
            return null;

        var (jwt, _) = MachineAuthTokenHelper.CreateMachineJwt(
            _environmentConfig,
            tenantId.Value,
            ownerUserId.Value,
            owner.UserName,
            machineId: null);
        return jwt;
    }

    private async Task<bool> EnsureRecordingContainerAsync(string containerName)
    {
        if (string.IsNullOrWhiteSpace(containerName))
        {
            _logger.LogWarning(
                "Voice recording container is unknown; the session will not be recorded. TenantId: {TenantId}",
                _currentTenantService.CurrentTenantId);
            return false;
        }

        try
        {
            // IMPORTANT NOTE: the worker cannot create the destination container,
            // so the tenant container is prepared before the worker starts its recording.
            await BlobStorage.CreateContainerAsync(containerName);
            return true;
        }
        catch (Exception exception)
        {
            _logger.LogWarning(
                exception,
                "Voice recording storage is unavailable; the session will not be recorded.");
            return false;
        }
    }

    private async Task<bool> IsRecordingRedactionRequiredAsync(
        Guid? flowVersionId,
        Guid tenantId,
        CancellationToken cancellationToken)
    {
        var graph = await _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(version => version.Id == flowVersionId && version.TenantId == tenantId)
            .IgnoreQueryFilters()
            .Select(version => new { version.ReactFlowObject })
            .FirstOrDefaultAsync(cancellationToken);
        if (graph is null)
            return true;

        var redaction = VoiceAgentGraphHelpers.GetRedactionSettings(graph.ReactFlowObject);
        return redaction.RecordingEnabled && redaction.Categories.Count > 0;
    }

    private IAzureBlobStorageService BlobStorage =>
        _serviceProvider.GetRequiredService<IAzureBlobStorageService>();

    private sealed class LlmPipelineVoiceSession
    {
        [JsonPropertyName("room_name")]
        public string RoomName { get; init; } = string.Empty;

        [JsonPropertyName("server_url")]
        public string ServerUrl { get; init; } = string.Empty;

        [JsonPropertyName("client_token")]
        public string ClientToken { get; init; } = string.Empty;

        [JsonPropertyName("expires_in")]
        public int ExpiresIn { get; init; }

        [JsonPropertyName("conversation_id")]
        public string ConversationId { get; init; } = string.Empty;

        [JsonPropertyName("agent_name")]
        public string AgentName { get; init; } = string.Empty;

        [JsonPropertyName("mode")]
        public string Mode { get; init; } = "live";
    }
}
