using WorkspaceAPIs.Features.VoiceSessions.Helpers;

namespace WorkspaceAPIs.Services;

public class ConversationService : IConversationService
{
    private const int MinMessageSearchLength = 3;

    private readonly ILogger<ConversationService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly TenantDbContext _tenantDbContext;
    private readonly IServiceProvider _serviceProvider;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly Guid _userId;
    private readonly string _accessToken;

    public ConversationService(
        ILogger<ConversationService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        IResourceUserAccessService resourceUserAccessService,
        EnvironmentConfig environmentConfig,
        ICurrentTenantService currentTenantService,
        TenantDbContext tenantDbContext,
        IServiceProvider serviceProvider,
        IHttpClientFactory httpClientFactory)
    {
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        _accessToken = GetJwtOfRequestUtil.GetJwtOfRequest(httpContextAccessor.HttpContext) ?? string.Empty;

        _logger = logger;
        _unitOfWork = unitOfWork;
        _resourceUserAccessService = resourceUserAccessService;
        _environmentConfig = environmentConfig;
        _currentTenantService = currentTenantService;
        _tenantDbContext = tenantDbContext;
        _serviceProvider = serviceProvider;
        _httpClientFactory = httpClientFactory;
    }

    public async Task<ServiceResponse<IEnumerable<ConversationDto>>> GetActiveConversationsAsync(Guid flowVersionId)
    {
        var serviceResponse = new ServiceResponse<IEnumerable<ConversationDto>>
        {
            Data = null,
            Message = "Failed to retrieve active conversations. Please try again."
        };

        try
        {
            var rows = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.FlowVersionId == flowVersionId &&
                    w.UserId == _userId &&
                    w.Status != ConversationStatusEnum.Archived
                )
                .OrderByDescending(o => o.CreatedOn)
                .Select(w => new ConversationDtoRow
                {
                    Id = w.Id,
                    UserId = w.UserId,
                    FlowVersionId = w.FlowVersionId,
                    Title = w.Title,
                    Status = w.Status,
                    Channel = w.Channel,
                    CreatedOn = w.CreatedOn,
                    LastModifiedOn = w.LastModifiedOn,
                    IsShared = w.ShareToken != null,
                    ModelProvider = w.ModelProvider,
                    ModelId = w.ModelId,
                    ReasoningEffort = w.ReasoningEffort,
                    WebSearch = w.WebSearch,
                    FlowType = w.FlowVersion != null ? w.FlowVersion.Flow.Type : (FlowTypesEnum?)null,
                    AgentName = w.FlowVersion != null ? w.FlowVersion.Flow.Name : null,
                    LatestMessage = w.Messages
                        .OrderByDescending(m => m.CreatedOn)
                        .Select(m => m.Content)
                        .FirstOrDefault(),
                })
                .ToListAsync();

            serviceResponse.Data = rows.Select(ToConversationDto).ToList();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Active conversations retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[GetActiveConversations] Failed for FlowVersionId {FlowVersionId}, UserId {UserId}", flowVersionId, _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<IEnumerable<ConversationDto>>> GetArchivedConversationsAsync(Guid flowVersionId)
    {
        var serviceResponse = new ServiceResponse<IEnumerable<ConversationDto>>
        {
            Data = null,
            Message = "Failed to retrieve archived conversations. Please try again."
        };

        try
        {
            var rows = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.FlowVersionId == flowVersionId &&
                    w.UserId == _userId &&
                    w.Status == ConversationStatusEnum.Archived
                )
                .OrderByDescending(o => o.LastModifiedOn)
                .Select(w => new ConversationDtoRow
                {
                    Id = w.Id,
                    UserId = w.UserId,
                    FlowVersionId = w.FlowVersionId,
                    Title = w.Title,
                    Status = w.Status,
                    Channel = w.Channel,
                    CreatedOn = w.CreatedOn,
                    LastModifiedOn = w.LastModifiedOn,
                    IsShared = w.ShareToken != null,
                    ModelProvider = w.ModelProvider,
                    ModelId = w.ModelId,
                    ReasoningEffort = w.ReasoningEffort,
                    WebSearch = w.WebSearch,
                    FlowType = w.FlowVersion != null ? w.FlowVersion.Flow.Type : (FlowTypesEnum?)null,
                    AgentName = w.FlowVersion != null ? w.FlowVersion.Flow.Name : null,
                    LatestMessage = w.Messages
                        .OrderByDescending(m => m.CreatedOn)
                        .Select(m => m.Content)
                        .FirstOrDefault(),
                })
                .ToListAsync();

            serviceResponse.Data = rows.Select(ToConversationDto).ToList();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Archived conversations retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[GetArchivedConversations] Failed for FlowVersionId {FlowVersionId}, UserId {UserId}", flowVersionId, _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<IEnumerable<ConversationDto>>> GetLandingActiveConversationsAsync()
    {
        var serviceResponse = new ServiceResponse<IEnumerable<ConversationDto>>
        {
            Data = null,
            Message = "Failed to retrieve active conversations. Please try again."
        };

        try
        {
            var conversations = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.FlowVersionId == null &&
                    w.UserId == _userId &&
                    w.Status != ConversationStatusEnum.Archived
                )
                .OrderByDescending(o => o.CreatedOn)
                .ToListAsync();

            serviceResponse.Data = conversations.Adapt<List<ConversationDto>>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Active conversations retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[GetLandingActiveConversations] Failed for UserId {UserId}", _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<IEnumerable<ConversationDto>>> GetLandingArchivedConversationsAsync()
    {
        var serviceResponse = new ServiceResponse<IEnumerable<ConversationDto>>
        {
            Data = null,
            Message = "Failed to retrieve archived conversations. Please try again."
        };

        try
        {
            var conversations = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.FlowVersionId == null &&
                    w.UserId == _userId &&
                    w.Status == ConversationStatusEnum.Archived
                )
                .OrderByDescending(o => o.LastModifiedOn)
                .ToListAsync();

            serviceResponse.Data = conversations.Adapt<List<ConversationDto>>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Archived conversations retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[GetLandingArchivedConversations] Failed for UserId {UserId}", _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<IEnumerable<LandingConversationDto>>> GetLandingConversationsAsync(string? search, bool archived, Guid? projectId, bool shared, int skip, int take)
    {
        var serviceResponse = ServiceResponse<IEnumerable<LandingConversationDto>>.Create("Failed to retrieve conversations", 500);

        try
        {
            var accessibleFlowVersionIds = await _resourceUserAccessService.GetAccessibleResourceIdsAsync(
                _userId,
                ResourceTypeEnum.FlowVersion,
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.Edit,
                ResourceAccessTypeEnum.View);

            var tenantId = _currentTenantService.CurrentTenantId;
            var spaceId = _currentTenantService.CurrentSpaceId;

            // IMPORTANT NOTE: the query bypasses the global Tenant/Space filter so the joined agent
            // lookup escapes the space filter: a flow version ID is globally unique within a tenant and
            // the conversation stamps the caller's space, so an agent from another space must still list.
            // The conversation's own tenant+space scope is re-applied manually below; only the agent lookup is space-agnostic.
            var query = _unitOfWork.ConversationRepo.GetByConditionAsync(w =>
                w.UserId == _userId &&
                w.TenantId == tenantId &&
                (spaceId == Guid.Empty ? w.SpaceId == null : w.SpaceId == spaceId) &&
                (shared || (w.Status == ConversationStatusEnum.Archived) == archived) &&
                (
                    (w.FlowVersionId == null && w.Title != null) ||
                    (w.FlowVersionId != null &&
                     w.FlowVersion != null &&
                     w.FlowVersion.TenantId == tenantId &&
                     w.FlowVersion.Flow.Type == FlowTypesEnum.ChatAgent &&
                     w.FlowVersion.IsPublished &&
                     !w.FlowVersion.IsArchived &&
                     (w.FlowVersion.IsTenantWideAccess ||
                      w.FlowVersion.CreatedByUserId == _userId ||
                      accessibleFlowVersionIds.Contains(w.FlowVersionId.Value)))
                ))
                .IgnoreQueryFilters();

            var trimmedSearch = search?.Trim();
            if (!string.IsNullOrEmpty(trimmedSearch))
            {
                var pattern = $"%{SearchByQueryHelpers.EscapeLikePattern(trimmedSearch)}%";
                query = trimmedSearch.Length < MinMessageSearchLength
                    ? query.Where(w =>
                        EF.Functions.ILike(w.Title!, pattern, "\\") ||
                        (w.FlowVersionId != null &&
                         EF.Functions.ILike(w.FlowVersion!.Flow!.Name, pattern, "\\")))
                    : query.Where(w =>
                        EF.Functions.ILike(w.Title!, pattern, "\\") ||
                        (w.FlowVersionId != null &&
                         EF.Functions.ILike(w.FlowVersion!.Flow!.Name, pattern, "\\")) ||
                        w.Messages.Any(m => EF.Functions.ILike(m.Content, pattern, "\\")));
            }

            if (projectId.HasValue)
            {
                query = query.Where(w => w.ProjectId == projectId.Value);
            }

            if (shared)
            {
                query = query.Where(w => w.ShareToken != null);
            }

            var rows = await query
                .OrderByDescending(o => o.IsPinned)
                .ThenByDescending(o => o.LastModifiedOn)
                .ThenByDescending(o => o.Id)
                .Skip(Math.Max(skip, 0))
                .Take(Math.Clamp(take, 1, 100))
                .Select(s => new
                {
                    s.Id,
                    s.FlowVersionId,
                    s.Title,
                    s.LastModifiedOn,
                    s.IsPinned,
                    s.ProjectId,
                    IsShared = s.ShareToken != null,
                    AgentName = s.FlowVersion != null && s.FlowVersion.Flow != null
                        ? s.FlowVersion.Flow.Name
                        : null,
                    LatestMessage = s.Messages
                        .OrderByDescending(m => m.CreatedOn)
                        .Select(m => m.Content)
                        .FirstOrDefault(),
                })
                .ToListAsync();

            var conversations = rows
                .Select(row => new LandingConversationDto
                {
                    Id = row.Id,
                    FlowVersionId = row.FlowVersionId,
                    Title = row.FlowVersionId == null
                        ? row.Title ?? "Untitled Conversation"
                        : ConversationHelpers.BuildAgentConversationTitle(
                            row.AgentName,
                            row.Title ?? ConversationHelpers.ShortenConversationTitle(row.LatestMessage)),
                    LastModifiedOn = row.LastModifiedOn,
                    IsPinned = row.IsPinned,
                    ProjectId = row.ProjectId,
                    IsShared = row.IsShared,
                })
                .ToList();

            return serviceResponse.Update(null, 200, conversations);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[GetLandingConversations] Failed for UserId {UserId}", _userId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ConversationDto>> GetByIdAsync(Guid conversationId)
    {
        var serviceResponse = ServiceResponse<ConversationDto>.Create("Failed to retrieve conversation", 500);

        try
        {
            var row = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .Select(w => new ConversationDtoRow
                {
                    Id = w.Id,
                    UserId = w.UserId,
                    FlowVersionId = w.FlowVersionId,
                    Title = w.Title,
                    Status = w.Status,
                    Channel = w.Channel,
                    CreatedOn = w.CreatedOn,
                    LastModifiedOn = w.LastModifiedOn,
                    IsShared = w.ShareToken != null,
                    ModelProvider = w.ModelProvider,
                    ModelId = w.ModelId,
                    ReasoningEffort = w.ReasoningEffort,
                    WebSearch = w.WebSearch,
                    FlowType = w.FlowVersion != null ? w.FlowVersion.Flow.Type : (FlowTypesEnum?)null,
                    AgentName = w.FlowVersion != null ? w.FlowVersion.Flow.Name : null,
                    LatestMessage = w.Messages
                        .OrderByDescending(m => m.CreatedOn)
                        .Select(m => m.Content)
                        .FirstOrDefault(),
                })
                .SingleOrDefaultAsync();

            if (row == null)
                return serviceResponse.Update("Conversation not found", 404);

            return serviceResponse.Update(null, 200, ToConversationDto(row));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving conversation {conversationId} for User ID {userId}.", conversationId, _userId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ConversationDto>> CreateAsync(ConversationDto conversationDto)
    {
        var serviceResponse = new ServiceResponse<ConversationDto>
        {
            Data = null,
            Message = "Failed to create conversation. Please try again."
        };

        try
        {
            if (conversationDto.FlowVersionId is null)
            {
                var landingConversation = new Conversation
                {
                    UserId = _userId,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId,
                    Status = ConversationStatusEnum.Active,
                };

                await _unitOfWork.ConversationRepo.InsertAsync(landingConversation);

                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError(
                        "[CreateConversation] Failed to persist landing conversation. UserId: {UserId}",
                        _userId);

                    return serviceResponse;
                }

            var createdLandingRow = await GetConversationRowByIdAsync(landingConversation.Id);
            serviceResponse.Data = createdLandingRow is null
                ? landingConversation.Adapt<ConversationDto>()
                : ToConversationDto(createdLandingRow);
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "Conversation created successfully.";
                return serviceResponse;
            }

            var flowVersionId = conversationDto.FlowVersionId.Value;

            var flowVersion = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w =>
                    w.Id == flowVersionId &&
                    w.TenantId == _currentTenantService.CurrentTenantId &&
                    (w.Flow.Type == FlowTypesEnum.ChatAgent || w.Flow.Type == FlowTypesEnum.VoiceAgent) &&
                    w.IsPublished &&
                    !w.IsArchived)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (flowVersion == null)
            {
                _logger.LogWarning(
                    "[CreateConversation] FlowVersion not found or not valid. FlowVersionId: {FlowVersionId}, UserId: {UserId}",
                    conversationDto.FlowVersionId,
                    _userId);

                return serviceResponse.Update("Flow version not found.", 404);
            }

            var (hasAccess, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _userId,
                flowVersion.Id,
                ResourceTypeEnum.FlowVersion,
                flowVersion.CreatedByUserId,
                flowVersion.IsTenantWideAccess,
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.Edit,
                ResourceAccessTypeEnum.View);

            if (!hasAccess)
            {
                _logger.LogWarning(
                    "[CreateConversation] Unauthorized access attempt. FlowVersionId: {FlowVersionId}, UserId: {UserId}",
                    conversationDto.FlowVersionId,
                    _userId);

                return serviceResponse.Update("You do not have access to this agent.", 403);
            }

            conversationDto = TrimDtoStringPropsUtil.TrimDtoStringProps(conversationDto);

            var conversation = conversationDto.Adapt<Conversation>();

            conversation.UserId = _userId;
            conversation.CreatedByUserId = _userId;
            conversation.LastModifiedByUserId = _userId;
            conversation.Status = ConversationStatusEnum.Active;

            await _unitOfWork.ConversationRepo.InsertAsync(conversation);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError(
                    "[CreateConversation] Failed to persist conversation. FlowVersionId: {FlowVersionId}, UserId: {UserId}",
                    conversationDto.FlowVersionId,
                    _userId);

                return serviceResponse;
            }

            var createdRow = await GetConversationRowByIdAsync(conversation.Id);
            serviceResponse.Data = createdRow is null
                ? conversation.Adapt<ConversationDto>()
                : ToConversationDto(createdRow);
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Conversation created successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[CreateConversation] Unexpected error. FlowVersionId: {FlowVersionId}, UserId: {UserId}",
                conversationDto?.FlowVersionId,
                _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ConversationDto>> UpdateAsync(ConversationDto conversationDto)
    {
        var serviceResponse = new ServiceResponse<ConversationDto>
        {
            Data = null,
            Message = "Failed to update conversation. Please try again."
        };

        try
        {
            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.Id == conversationDto.Id &&
                    w.UserId == _userId)
                .SingleOrDefaultAsync();

            if (conversation == null)
            {
                serviceResponse.Message = "Conversation not found.";
                return serviceResponse;
            }

            conversationDto = TrimDtoStringPropsUtil.TrimDtoStringProps(conversationDto);

            var userId = conversation.UserId;
            var flowVersionId = conversation.FlowVersionId;

            conversationDto.Adapt(conversation);
            conversation.UserId = userId;
            conversation.FlowVersionId = flowVersionId;

            _unitOfWork.ConversationRepo.Update(conversation);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("[UpdateConversation] Failed for Id {ConversationId}", conversationDto.Id);
                return serviceResponse;
            }

            var updatedRow = await GetConversationRowByIdAsync(conversation.Id);
            serviceResponse.Data = updatedRow is null
                ? conversation.Adapt<ConversationDto>()
                : ToConversationDto(updatedRow);
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Conversation updated successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[UpdateConversation] Error for Id {ConversationId}", conversationDto.Id);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<bool>> UpdateLandingConversationTitleAsync(UpdateConversationTitleDto updateConversationTitleDto)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to rename conversation", 500);

        try
        {
            var title = updateConversationTitleDto.Title.Trim();
            if (title.Length == 0)
                return serviceResponse.Update("Title is required", 400);

            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.Id == updateConversationTitleDto.Id &&
                    w.UserId == _userId &&
                    (w.FlowVersionId == null ||
                     (w.FlowVersion != null && w.FlowVersion.Flow.Type == FlowTypesEnum.ChatAgent)))
                .Include(w => w.FlowVersion!)
                    .ThenInclude(v => v.Flow)
                .SingleOrDefaultAsync();

            if (conversation == null)
                return serviceResponse.Update("Conversation not found", 404);

            if (conversation.FlowVersionId != null)
                title = ConversationHelpers.BuildAgentConversationTitle(
                    conversation.FlowVersion?.Flow?.Name,
                    title);

            conversation.Title = ConversationHelpers.CapConversationTitle(title);
            _unitOfWork.ConversationRepo.Update(conversation);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse;

            return serviceResponse.Update(null, 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[UpdateLandingConversationTitle] Failed for Id {ConversationId}", updateConversationTitleDto.Id);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> UpdateLandingConversationPinAsync(UpdateConversationPinDto updateConversationPinDto)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to pin conversation", 500);

        try
        {
            var updated = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.Id == updateConversationPinDto.Id &&
                    w.UserId == _userId &&
                    (w.FlowVersionId == null ||
                     (w.FlowVersion != null && w.FlowVersion.Flow.Type == FlowTypesEnum.ChatAgent)))
                .ExecuteUpdateAsync(setters => setters.SetProperty(c => c.IsPinned, updateConversationPinDto.IsPinned));

            return updated == 0
                ? serviceResponse.Update("Conversation not found", 404)
                : serviceResponse.Update(null, 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[UpdateLandingConversationPin] Failed for Id {ConversationId}", updateConversationPinDto.Id);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> UpdateLandingConversationSettingsAsync(UpdateConversationSettingsDto updateConversationSettingsDto)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to save chat settings", 500);

        try
        {
            var updated = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.Id == updateConversationSettingsDto.Id &&
                    w.FlowVersionId == null &&
                    w.UserId == _userId)
                .ExecuteUpdateAsync(setters => setters
                    .SetProperty(c => c.ModelProvider, updateConversationSettingsDto.ModelProvider)
                    .SetProperty(c => c.ModelId, updateConversationSettingsDto.ModelId)
                    .SetProperty(c => c.ReasoningEffort, updateConversationSettingsDto.ReasoningEffort)
                    .SetProperty(c => c.WebSearch, updateConversationSettingsDto.WebSearch));

            return updated == 0
                ? serviceResponse.Update("Conversation not found", 404)
                : serviceResponse.Update(null, 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[UpdateLandingConversationSettings] Failed for Id {ConversationId}", updateConversationSettingsDto.Id);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> UpdateLandingConversationProjectAsync(UpdateConversationProjectDto updateConversationProjectDto)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to move conversation", 500);

        try
        {
            if (updateConversationProjectDto.ProjectId.HasValue)
            {
                var projectExists = await _unitOfWork.ChatProjectRepo
                    .GetByConditionAsync(w => w.Id == updateConversationProjectDto.ProjectId.Value && w.UserId == _userId)
                    .AnyAsync();

                if (!projectExists)
                    return serviceResponse.Update("Project not found", 404);
            }

            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.Id == updateConversationProjectDto.Id &&
                    w.UserId == _userId &&
                    (w.FlowVersionId == null ||
                     (w.FlowVersion != null && w.FlowVersion.Flow.Type == FlowTypesEnum.ChatAgent)))
                .SingleOrDefaultAsync();

            if (conversation == null)
                return serviceResponse.Update("Conversation not found", 404);

            conversation.ProjectId = updateConversationProjectDto.ProjectId;
            _unitOfWork.ConversationRepo.Update(conversation);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse;

            return serviceResponse.Update(null, 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[UpdateLandingConversationProject] Failed for Id {ConversationId}", updateConversationProjectDto.Id);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> ArchiveAsync(Guid conversationId)
    {
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to archive conversation. Please try again."
        };

        try
        {
            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .SingleOrDefaultAsync();

            if (conversation == null)
            {
                _logger.LogWarning(
                    "[ArchiveConversation] Conversation not found or access denied. ConversationId: {ConversationId}, UserId: {UserId}",
                    conversationId,
                    _userId);

                serviceResponse.Message = "Conversation not found.";
                return serviceResponse;
            }

            if (conversation.Status == ConversationStatusEnum.Archived)
            {
                serviceResponse.Data = true;
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "Conversation is already archived.";
                return serviceResponse;
            }

            conversation.Status = ConversationStatusEnum.Archived;
            conversation.LastModifiedOn = DateTimeOffset.UtcNow;
            conversation.LastModifiedByUserId = _userId;

            _unitOfWork.ConversationRepo.Update(conversation);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError(
                    "[ArchiveConversation] Failed to persist changes. ConversationId: {ConversationId}, UserId: {UserId}",
                    conversationId,
                    _userId);

                return serviceResponse;
            }

            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Conversation archived successfully.";

            _ = Task.Run(() => DispatchTranscriptWebhookAsync(conversation.Id, _accessToken));
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[ArchiveConversation] Unexpected error. ConversationId: {ConversationId}, UserId: {UserId}",
                conversationId,
                _userId);
        }

        return serviceResponse;
    }

    private async Task DispatchTranscriptWebhookAsync(Guid conversationId, string accessToken)
    {
        try
        {
            using var scope = _serviceProvider.CreateScope();
            var unitOfWork = scope.ServiceProvider.GetRequiredService<IUnitOfWork>();

            var conversation = await unitOfWork.ConversationRepo
                .GetByConditionAsync(conversation => conversation.Id == conversationId)
                .SingleOrDefaultAsync();
            if (conversation?.FlowVersionId is null)
                return;

            var flowVersion = await unitOfWork.FlowVersionRepo
                .GetByConditionAsync(f => f.Id == conversation.FlowVersionId)
                .Include(f => f.Flow)
                .FirstOrDefaultAsync();

            if (flowVersion?.Flow?.Type != FlowTypesEnum.VoiceAgent)
                return;

            if (!VoiceAgentGraphHelpers.IsTranscriptWebhookEnabled(flowVersion.ReactFlowObject))
                return;

            var webhookUrl = VoiceAgentGraphHelpers.GetTranscriptWebhookUrl(flowVersion.ReactFlowObject);
            if (string.IsNullOrWhiteSpace(webhookUrl))
                return;

            // IMPORTANT NOTE: new publishes store only a credential reference so flow GET never
            // exposes the secret; already-published plain-secret webhooks keep delivering until
            // they migrate, otherwise their transcripts would silently stop.
            var credentialName = VoiceAgentGraphHelpers.GetTranscriptWebhookCredentialName(flowVersion.ReactFlowObject);
            var legacySecret = VoiceAgentGraphHelpers.GetTranscriptWebhookSecret(flowVersion.ReactFlowObject);
            if (string.IsNullOrWhiteSpace(credentialName) && string.IsNullOrWhiteSpace(legacySecret))
            {
                _logger.LogWarning(
                    "[ArchiveConversation] Transcript webhook skipped; signing credential is not configured. ConversationId: {ConversationId}",
                    conversationId);
                return;
            }

            if (string.IsNullOrWhiteSpace(credentialName) && !string.IsNullOrWhiteSpace(legacySecret))
            {
                _logger.LogWarning(
                    "[ArchiveConversation] Transcript webhook uses a legacy plain-text secret readable via flow GET; migrate to a credential reference. ConversationId: {ConversationId}",
                    conversationId);
            }

            var redaction = VoiceAgentGraphHelpers.GetRedactionSettings(flowVersion.ReactFlowObject);

            var endpoint = $"{_environmentConfig.LlmPipelineApiBaseUrl}/api/chat/conversations/{conversationId}/transcript-webhook";
            var jsonContent = new StringContent(
                System.Text.Json.JsonSerializer.Serialize(new
                {
                    webhook_url = webhookUrl,
                    webhook_secret = legacySecret,
                    webhook_credential_name = credentialName,
                    redaction = new
                    {
                        transcriptEnabled = redaction.TranscriptEnabled,
                        recordingEnabled = redaction.RecordingEnabled,
                        categories = redaction.Categories,
                        ai = redaction.Ai,
                    },
                }),
                Encoding.UTF8,
                "application/json");

            var httpClient = _httpClientFactory.CreateClient();
            httpClient.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
            httpClient.Timeout = TimeSpan.FromSeconds(20);

            using var response = await httpClient.PostAsync(endpoint, jsonContent);
            if (!response.IsSuccessStatusCode)
            {
                _logger.LogWarning(
                    "[ArchiveConversation] Transcript webhook dispatch returned {StatusCode}. ConversationId: {ConversationId}",
                    response.StatusCode,
                    conversationId);
            }
        }
        catch (Exception ex)
        {
            _logger.LogWarning(
                ex,
                "[ArchiveConversation] Transcript webhook dispatch failed. ConversationId: {ConversationId}",
                conversationId);
        }
    }

    public async Task<ServiceResponse<bool>> UnarchiveAsync(Guid conversationId)
    {
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to unarchive conversation. Please try again."
        };

        try
        {
            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .SingleOrDefaultAsync();

            if (conversation == null)
            {
                _logger.LogWarning(
                    "[UnarchiveConversation] Conversation not found or access denied. ConversationId: {ConversationId}, UserId: {UserId}",
                    conversationId,
                    _userId);

                serviceResponse.Message = "Conversation not found.";
                return serviceResponse;
            }

            if (conversation.Status == ConversationStatusEnum.Active)
            {
                serviceResponse.Data = true;
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "Conversation is already active.";
                return serviceResponse;
            }

            conversation.Status = ConversationStatusEnum.Active;
            conversation.LastModifiedByUserId = _userId;
            conversation.LastModifiedOn = DateTimeOffset.UtcNow; ;

            _unitOfWork.ConversationRepo.Update(conversation);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError(
                    "[UnarchiveConversation] Failed to persist changes. ConversationId: {ConversationId}, UserId: {UserId}",
                    conversationId,
                    _userId);

                return serviceResponse;
            }

            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Conversation unarchived successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[UnarchiveConversation] Unexpected error. ConversationId: {ConversationId}, UserId: {UserId}",
                conversationId,
                _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<string>> ShareAsync(Guid conversationId)
    {
        var serviceResponse = new ServiceResponse<string>
        {
            Data = null,
            Message = "Failed to share conversation. Please try again."
        };

        try
        {
            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .SingleOrDefaultAsync();

            if (conversation == null)
            {
                serviceResponse.Message = "Conversation not found.";
                return serviceResponse;
            }

            if (!string.IsNullOrEmpty(conversation.ShareToken))
            {
                serviceResponse.Data = conversation.ShareToken;
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "Conversation is already shared.";
                return serviceResponse;
            }

            conversation.ShareToken = Guid.NewGuid().ToString("N");
            conversation.LastModifiedByUserId = _userId;
            conversation.LastModifiedOn = DateTimeOffset.UtcNow;

            _unitOfWork.ConversationRepo.Update(conversation);

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            serviceResponse.Data = conversation.ShareToken;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Conversation shared successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[ShareConversation] Unexpected error. ConversationId: {ConversationId}, UserId: {UserId}",
                conversationId,
                _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<bool>> UnshareAsync(Guid conversationId)
    {
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to stop sharing conversation. Please try again."
        };

        try
        {
            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .SingleOrDefaultAsync();

            if (conversation == null)
            {
                serviceResponse.Message = "Conversation not found.";
                return serviceResponse;
            }

            conversation.ShareToken = null;
            conversation.LastModifiedByUserId = _userId;
            conversation.LastModifiedOn = DateTimeOffset.UtcNow;

            _unitOfWork.ConversationRepo.Update(conversation);

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Sharing stopped successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[UnshareConversation] Unexpected error. ConversationId: {ConversationId}, UserId: {UserId}",
                conversationId,
                _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ConversationDto>> GetSharedAsync(string shareToken)
    {
        var serviceResponse = ServiceResponse<ConversationDto>.Create("Failed to retrieve shared conversation", 500);

        try
        {
            if (string.IsNullOrWhiteSpace(shareToken))
                return serviceResponse.Update("Shared conversation not found", 404);

            var row = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.ShareToken == shareToken)
                .Select(w => new ConversationDtoRow
                {
                    Id = w.Id,
                    UserId = w.UserId,
                    FlowVersionId = w.FlowVersionId,
                    Title = w.Title,
                    Status = w.Status,
                    Channel = w.Channel,
                    CreatedOn = w.CreatedOn,
                    LastModifiedOn = w.LastModifiedOn,
                    IsShared = w.ShareToken != null,
                    ModelProvider = w.ModelProvider,
                    ModelId = w.ModelId,
                    ReasoningEffort = w.ReasoningEffort,
                    WebSearch = w.WebSearch,
                    FlowType = w.FlowVersion != null ? w.FlowVersion.Flow.Type : (FlowTypesEnum?)null,
                    AgentName = w.FlowVersion != null ? w.FlowVersion.Flow.Name : null,
                    LatestMessage = w.Messages
                        .OrderByDescending(m => m.CreatedOn)
                        .Select(m => m.Content)
                        .FirstOrDefault(),
                })
                .SingleOrDefaultAsync();

            if (row == null)
                return serviceResponse.Update("Shared conversation not found", 404);

            return serviceResponse.Update(null, 200, ToConversationDto(row));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving shared conversation.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> ArchiveBulkAsync(IEnumerable<Guid> conversationIds)
    {
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to archive conversations. Please try again."
        };

        try
        {
            if (conversationIds == null || !conversationIds.Any())
            {
                _logger.LogWarning("[ArchiveBulk] Empty or null conversationIds received. UserId: {UserId}", _userId);
                serviceResponse.Message = "No conversation ids provided.";
                return serviceResponse;
            }

            var conversations = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => conversationIds.Contains(w.Id) && w.UserId == _userId)
                .ToListAsync();

            if (!conversations.Any())
            {
                _logger.LogWarning(
                    "[ArchiveBulk] No matching conversations found. UserId: {UserId}, RequestedCount: {Count}",
                    _userId,
                    conversationIds.Count());

                serviceResponse.Message = "No conversations found.";
                return serviceResponse;
            }

            var conversationsToArchive = conversations
                .Where(w => w.Status != ConversationStatusEnum.Archived)
                .ToList();

            if (!conversationsToArchive.Any())
            {
                serviceResponse.Data = true;
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "All conversations are already archived.";
                return serviceResponse;
            }

            conversationsToArchive.ForEach(c =>
            {
                c.Status = ConversationStatusEnum.Archived;
                c.LastModifiedByUserId = _userId;
                c.LastModifiedOn = DateTimeOffset.UtcNow;
            });

            _unitOfWork.ConversationRepo.Update(conversationsToArchive);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError(
                    "[ArchiveBulk] Failed to persist changes. UserId: {UserId}, Count: {Count}",
                    _userId,
                    conversationsToArchive.Count);

                return serviceResponse;
            }

            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = $"{conversationsToArchive.Count} conversations archived successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[ArchiveBulk] Unexpected error. UserId: {UserId}, RequestedCount: {Count}",
                _userId,
                conversationIds?.Count());
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<bool>> DeleteAsync(Guid conversationId)
    {
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to delete conversation."
        };

        try
        {
            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .SingleOrDefaultAsync();

            if (conversation == null)
            {
                _logger.LogWarning(
                    "[DeleteConversation] Conversation not found or access denied. ConversationId: {ConversationId}, UserId: {UserId}",
                    conversationId,
                    _userId);

                serviceResponse.Message = "Conversation not found.";
                return serviceResponse;
            }

            if (!await DeleteVoiceRecordingsAsync(new[] { conversation }))
                return serviceResponse;

            var artifactBlobPaths = await GetChatArtifactBlobPathsAsync(new[] { conversation.Id });

            // Delete entity
            _unitOfWork.ConversationRepo.Delete(conversation);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError(
                    "[DeleteConversation] Failed to persist delete. ConversationId: {ConversationId}, UserId: {UserId}",
                    conversationId,
                    _userId);

                return serviceResponse;
            }

            await DeleteChatArtifactBlobsAsync(artifactBlobPaths);

            // Assign success response
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Conversation deleted successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[DeleteConversation] Unexpected error. ConversationId: {ConversationId}, UserId: {UserId}",
                conversationId,
                _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<int>> DeleteMultipleConversationsAsync(IEnumerable<Guid> conversationIds)
    {
        var serviceResponse = ServiceResponse<int>.Create("Failed to delete conversations", 500);

        try
        {
            var distinctIds = conversationIds?.Distinct().ToList() ?? [];
            if (distinctIds.Count == 0)
                return serviceResponse.Update("No conversation ids provided.", 400);

            var conversations = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => distinctIds.Contains(w.Id) && w.UserId == _userId)
                .ToListAsync();

            if (conversations.Count == 0)
                return serviceResponse.Update("Conversations not found", 404);

            if (!await DeleteVoiceRecordingsAsync(conversations))
                return serviceResponse.Update("Failed to delete voice recordings", 500);

            var artifactBlobPaths = await GetChatArtifactBlobPathsAsync(conversations.Select(w => w.Id).ToList());

            _unitOfWork.ConversationRepo.Delete(conversations);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("An error occurred while saving changes.", 500);

            await DeleteChatArtifactBlobsAsync(artifactBlobPaths);

            return serviceResponse.Update($"{conversations.Count} conversations deleted", 200, conversations.Count);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while deleting conversations for UserId {UserId}", _userId);
            return serviceResponse;
        }
    }

    private static ConversationDto ToConversationDto(ConversationDtoRow row) => new()
    {
        Id = row.Id,
        UserId = row.UserId,
        FlowVersionId = row.FlowVersionId,
        Title = ConversationHelpers.BuildConversationTitle(
            row.FlowVersionId,
            row.FlowType,
            row.AgentName,
            row.Title,
            row.LatestMessage),
        Status = row.Status,
        Channel = row.Channel,
        CreatedOn = row.CreatedOn,
        LastModifiedOn = row.LastModifiedOn,
        IsShared = row.IsShared,
        ModelProvider = row.ModelProvider,
        ModelId = row.ModelId,
        ReasoningEffort = row.ReasoningEffort,
        WebSearch = row.WebSearch,
    };

    private Task<ConversationDtoRow?> GetConversationRowByIdAsync(Guid conversationId) =>
        _unitOfWork.ConversationRepo
            .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
            .Select(w => new ConversationDtoRow
            {
                Id = w.Id,
                UserId = w.UserId,
                FlowVersionId = w.FlowVersionId,
                Title = w.Title,
                Status = w.Status,
                Channel = w.Channel,
                CreatedOn = w.CreatedOn,
                LastModifiedOn = w.LastModifiedOn,
                IsShared = w.ShareToken != null,
                ModelProvider = w.ModelProvider,
                ModelId = w.ModelId,
                ReasoningEffort = w.ReasoningEffort,
                WebSearch = w.WebSearch,
                FlowType = w.FlowVersion != null ? w.FlowVersion.Flow.Type : (FlowTypesEnum?)null,
                AgentName = w.FlowVersion != null ? w.FlowVersion.Flow.Name : null,
                LatestMessage = w.Messages
                    .OrderByDescending(m => m.CreatedOn)
                    .Select(m => m.Content)
                    .FirstOrDefault(),
            })
            .SingleOrDefaultAsync();

    private async Task<List<string>> GetChatArtifactBlobPathsAsync(IReadOnlyCollection<Guid> conversationIds)
    {
        if (string.IsNullOrWhiteSpace(_environmentConfig.AzureBlobStorageConnectionString))
            return [];

        return await _unitOfWork.ChatArtifactRepo
            .GetByConditionAsync(w => conversationIds.Contains(w.ConversationId) && w.BlobPath.StartsWith(ChatArtifactsHelpers.BlobPrefix))
            .Select(w => new { w.ConversationId, w.BlobPath })
            .ToListAsync()
            .ContinueWith(task => task.Result
                .Where(w => w.BlobPath.StartsWith($"{ChatArtifactsHelpers.BlobPrefix}{w.ConversationId}/", StringComparison.Ordinal))
                .Select(w => w.BlobPath)
                .ToList());
    }

    private async Task DeleteChatArtifactBlobsAsync(IReadOnlyCollection<string> blobPaths)
    {
        if (blobPaths.Count == 0)
            return;

        try
        {
            // IMPORTANT NOTE: the storage client is resolved lazily because its
            // constructor throws when no Azure connection string is configured.
            var blobStorage = _serviceProvider.GetRequiredService<IAzureBlobStorageService>();
            foreach (var blobPath in blobPaths)
            {
                try
                {
                    await blobStorage.DeleteFileAsync(_currentTenantService.CurrentTenantContainerName, blobPath);
                }
                catch (Exception exception)
                {
                    _logger.LogError(exception, "[DeleteConversation] Blob {BlobPath} of a deleted chat file could not be removed.", blobPath);
                }
            }
        }
        catch (Exception exception)
        {
            _logger.LogWarning(exception, "[DeleteConversation] Chat file storage is unavailable.");
        }
    }

    private async Task<bool> DeleteVoiceRecordingsAsync(IEnumerable<Conversation> conversations)
    {
        var voiceConversations = conversations
            .Where(conversation => conversation.Channel == ConversationChannelEnum.Voice)
            .ToList();
        if (voiceConversations.Count == 0)
            return true;

        IAzureBlobStorageService blobStorage;
        try
        {
            // IMPORTANT NOTE: the storage client is resolved lazily because its
            // constructor throws when no Azure connection string is configured.
            blobStorage = _serviceProvider.GetRequiredService<IAzureBlobStorageService>();
        }
        catch (Exception exception)
        {
            _logger.LogWarning(exception, "[DeleteConversation] Voice recording storage is unavailable.");
            return true;
        }

        var containerNames = new Dictionary<Guid, string?>();
        foreach (var conversation in voiceConversations)
        {
            if (!containerNames.TryGetValue(conversation.TenantId, out var tenantContainer))
            {
                tenantContainer = await VoiceRecordingHelpers.GetTenantContainerNameAsync(
                    _tenantDbContext,
                    conversation.TenantId);
                containerNames[conversation.TenantId] = tenantContainer;
            }

            // IMPORTANT NOTE: an unprovisioned tenant still falls back to the legacy shared
            // container, so a missing container never makes the conversation undeletable.
            if (!await VoiceRecordingHelpers.TryDeleteRecordingAsync(
                blobStorage,
                tenantContainer,
                conversation.TenantId,
                conversation.Id))
            {
                _logger.LogError(
                    "[DeleteConversation] Failed to delete the voice recording. ConversationId: {ConversationId}",
                    conversation.Id);
                return false;
            }
        }

        return true;
    }
}

/// <summary>
/// The conversation fields the DTO needs plus the latest message and agent data used for its title.
/// </summary>
internal sealed class ConversationDtoRow
{
    public Guid Id { get; set; }
    public Guid UserId { get; set; }
    public Guid? FlowVersionId { get; set; }
    public string? Title { get; set; }
    public ConversationStatusEnum Status { get; set; }
    public ConversationChannelEnum Channel { get; set; }
    public DateTimeOffset CreatedOn { get; set; }
    public DateTimeOffset LastModifiedOn { get; set; }
    public bool IsShared { get; set; }
    public string? ModelProvider { get; set; }
    public string? ModelId { get; set; }
    public string? ReasoningEffort { get; set; }
    public bool? WebSearch { get; set; }
    public FlowTypesEnum? FlowType { get; set; }
    public string? AgentName { get; set; }
    public string? LatestMessage { get; set; }
}
