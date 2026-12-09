namespace WorkspaceAPIs.Services;

public class AssistChatService : IAssistChatService
{
    private readonly ILogger<AssistChatService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IResourceFlowAccessService _resourceFlowAccessService;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly Guid _userId;

    public AssistChatService(
        ILogger<AssistChatService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        IResourceFlowAccessService resourceFlowAccessService,
        IResourceUserAccessService resourceUserAccessService,
        ICurrentTenantService currentTenantService)
    {
        // Extract and initialize current userId from JWT claims
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());

        _logger = logger;
        _unitOfWork = unitOfWork;
        _resourceFlowAccessService = resourceFlowAccessService;
        _resourceUserAccessService = resourceUserAccessService;
        _currentTenantService = currentTenantService;
    }

    // Retrieves all assigned (published) flow versions.
    public async Task<ServiceResponse<IEnumerable<AssistChatDto>>> GetPublishFlowVersionsAsync()
    {
        // Initialize response object with default failure state
        var serviceResponse = new ServiceResponse<IEnumerable<AssistChatDto>>
        {
            Data = null,
            Message = "Failed to retrieve assigned flow versions. Please try again."
        };

        try
        {
            var accessibleFlowVersionIds = await _resourceUserAccessService.GetAccessibleResourceIdsAsync(
                _userId,
                ResourceTypeEnum.FlowVersion,
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.Edit,
                ResourceAccessTypeEnum.View);

            // Fetch flow versions based on the following criteria:
            // - Flow type must be ChatAgent or VoiceAgent
            // - Only published and non-archived flow versions are included
            // - Flow version must be owned by or shared with the current user
            var flowVersions = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w =>
                    (w.Flow.Type == FlowTypesEnum.ChatAgent || w.Flow.Type == FlowTypesEnum.VoiceAgent) &&
                    w.IsPublished &&
                    !w.IsArchived &&
                    (w.IsTenantWideAccess || w.CreatedByUserId == _userId || accessibleFlowVersionIds.Contains(w.Id))
                )
                .Select(s => new AssistChatDto
                {
                    Id = s.Id,

                    // Flow metadata
                    Name = s.Flow != null ? s.Flow.Name : string.Empty,
                    Description = s.Flow != null ? s.Flow.Description : null,
                    VersionNumber = s.VersionNumber,
                    FlowType = s.Flow != null ? s.Flow.Type : FlowTypesEnum.ChatAgent,
                    IsArchived = s.IsArchived,
                    DefaultActions = FlowDefinitionUtil.GetDefaultActions(
                        s.FlowVersionHistories
                            .OrderByDescending(h => h.CreatedOn)
                            .Select(h => h.ReactFlowObject)
                            .FirstOrDefault() ?? string.Empty),
                    FirstSpeaker = VoiceAgentGraphHelpers.GetFirstSpeaker(
                        s.FlowVersionHistories
                            .OrderByDescending(h => h.CreatedOn)
                            .Select(h => h.ReactFlowObject)
                            .FirstOrDefault() ?? string.Empty),
                    VoiceIntroduction = VoiceAgentGraphHelpers.GetIntroduction(
                        s.FlowVersionHistories
                            .OrderByDescending(h => h.CreatedOn)
                            .Select(h => h.ReactFlowObject)
                            .FirstOrDefault() ?? string.Empty),
                    CallRecording = GetCallRecording(s.FlowVersionHistories),
                    CallRecordingConsentRequired = GetCallRecordingConsentRequired(s.FlowVersionHistories),

                    // Last modification details
                    LastModifiedByUsername = s.LastModifiedByUser != null
                        ? s.LastModifiedByUser.UserName
                        : null,

                    LastModifiedBy = s.LastModifiedByUser != null
                        ? s.LastModifiedByUser.FirstName + " " + s.LastModifiedByUser.LastName
                        : null,

                    LastModifiedOn = s.LastModifiedOn,

                    Timestamp = s.Conversations.Any() ? s.Conversations
                        .Where(w1 => w1.Status != ConversationStatusEnum.Archived && w1.UserId == _userId && w1.Messages.Any())
                        .Select(s1 => s1.Messages
                            .OrderByDescending(o => o.CreatedOn)
                            .Select(s2 => (DateTimeOffset?)s2.CreatedOn)
                            .FirstOrDefault() ?? s1.CreatedOn)
                        .OrderByDescending(o => o)
                        .FirstOrDefault()
                        : s.CreatedOn,

                    // Project conversations with latest activity details
                    Conversations = s.Conversations
                        // Include only active (non-archived) conversations
                        .Where(w1 => w1.Status != ConversationStatusEnum.Archived && w1.UserId == _userId && w1.Messages.Any())
                        .Select(s1 => new ConversationSummaryDto
                        {
                            Id = s1.Id,

                            // Use latest message content as conversation title
                            // Falls back to default if no messages exist
                            Title = s1.Messages
                                .OrderByDescending(o => o.CreatedOn)
                                .Select(s2 => s2.Content)
                                .FirstOrDefault() ?? "Untitled Conversation",

                            // Use latest message timestamp as activity indicator
                            // Falls back to conversation creation time if no messages exist
                            Timestamp = s1.Messages
                                .OrderByDescending(o => o.CreatedOn)
                                .Select(s2 => (DateTimeOffset?)s2.CreatedOn)
                                .FirstOrDefault() ?? s1.CreatedOn,

                            Status = s1.Status
                        })
                        // Order conversations by most recent activity (latest message timestamp)
                        .OrderByDescending(o => o.Timestamp)
                        .ToList()
                })

                // Order flow versions by latest conversation activity (descending)
                .OrderByDescending(o => o.Conversations
                    .Max(m => (DateTimeOffset?)m.Timestamp))
                .AsNoTracking()
                .ToListAsync();

            // Map entity list to DTO
            serviceResponse.Data = flowVersions;

            // Update response to success
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Assigned flow versions retrieved successfully.";
        }
        catch (Exception ex)
        {
            // Log failure with context
            _logger.LogError(ex, "Error retrieving assigned flow versions.");
        }

        return serviceResponse;
    }

    // Retrieves all archived flow versions.
    public async Task<ServiceResponse<IEnumerable<AssistChatDto>>> GetArchiveFlowVersionsAsync()
    {
        // Initialize response object
        var serviceResponse = new ServiceResponse<IEnumerable<AssistChatDto>>
        {
            Data = null,
            Message = "Failed to retrieve archived flow versions. Please try again."
        };

        try
        {
            var accessibleFlowVersionIds = await _resourceUserAccessService.GetAccessibleResourceIdsAsync(
                _userId,
                ResourceTypeEnum.FlowVersion,
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.Edit,
                ResourceAccessTypeEnum.View);

            // Fetch flow versions based on the following criteria:
            // - Flow must be of type ChatAgent or VoiceAgent
            // - Flow version must be published and not archived
            // - Flow version must be owned by or shared with the current user
            // - Must contain at least one non-archived conversation
            // - Each conversation can have messages (used to determine title and timestamp)
            // - Includes only non-archived conversations with their latest message details
            var flowVersions = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w =>
                    (w.Flow.Type == FlowTypesEnum.ChatAgent || w.Flow.Type == FlowTypesEnum.VoiceAgent) &&
                    w.IsPublished &&
                    !w.IsArchived &&
                    (w.IsTenantWideAccess || w.CreatedByUserId == _userId || accessibleFlowVersionIds.Contains(w.Id)) &&
                    w.Conversations.Any(a =>
                        a.Status == ConversationStatusEnum.Archived &&
                        a.UserId == _userId &&
                        a.Messages.Any())
                )
                .Select(s => new AssistChatDto
                {
                    Id = s.Id,
                    Name = s.Flow != null ? s.Flow.Name : string.Empty,
                    Description = s.Flow != null ? s.Flow.Description : null,
                    VersionNumber = s.VersionNumber,
                    FlowType = s.Flow != null ? s.Flow.Type : FlowTypesEnum.ChatAgent,
                    IsArchived = s.IsArchived,
                    DefaultActions = FlowDefinitionUtil.GetDefaultActions(
                        s.FlowVersionHistories
                            .OrderByDescending(h => h.CreatedOn)
                            .Select(h => h.ReactFlowObject)
                            .FirstOrDefault() ?? string.Empty),
                    FirstSpeaker = VoiceAgentGraphHelpers.GetFirstSpeaker(
                        s.FlowVersionHistories
                            .OrderByDescending(h => h.CreatedOn)
                            .Select(h => h.ReactFlowObject)
                            .FirstOrDefault() ?? string.Empty),
                    VoiceIntroduction = VoiceAgentGraphHelpers.GetIntroduction(
                        s.FlowVersionHistories
                            .OrderByDescending(h => h.CreatedOn)
                            .Select(h => h.ReactFlowObject)
                            .FirstOrDefault() ?? string.Empty),
                    CallRecording = GetCallRecording(s.FlowVersionHistories),
                    CallRecordingConsentRequired = GetCallRecordingConsentRequired(s.FlowVersionHistories),
                    LastModifiedByUsername = s.LastModifiedByUser != null
                        ? s.LastModifiedByUser.UserName
                        : null,

                    LastModifiedBy = s.LastModifiedByUser != null
                        ? s.LastModifiedByUser.FirstName + " " + s.LastModifiedByUser.LastName
                        : null,

                    LastModifiedOn = s.LastModifiedOn,

                    Timestamp = s.Conversations.Any() ? s.Conversations
                    .Where(w1 => w1.Status != ConversationStatusEnum.Archived && w1.UserId == _userId)
                    .Select(s1 => s1.Messages
                        .OrderByDescending(o => o.CreatedOn)
                        .Select(s2 => (DateTimeOffset?)s2.CreatedOn)
                        .FirstOrDefault() ?? s1.CreatedOn)
                    .OrderByDescending(o => o)
                    .FirstOrDefault()
                     : s.CreatedOn,

                    Conversations = s.Conversations
                        // Include only non-archived conversations
                        .Where(w1 => w1.Status == ConversationStatusEnum.Archived && w1.UserId == _userId && w1.Messages.Any())
                        .Select(s1 => new ConversationSummaryDto
                        {
                            Id = s1.Id,

                            // Latest message content used as conversation title
                            Title = s1.Messages
                                .OrderByDescending(o => o.CreatedOn)
                                .Select(s2 => s2.Content)
                                .FirstOrDefault() ?? "Untitled Conversation",

                            // Latest message timestamp; fallback to conversation creation time if no messages exist
                            Timestamp = s1.Messages
                                .OrderByDescending(o => o.CreatedOn)
                                .Select(s2 => (DateTimeOffset?)s2.CreatedOn)
                                .FirstOrDefault() ?? s1.CreatedOn,

                            Status = s1.Status
                        })
                        // Sort conversations by most recent activity (latest message)
                        .OrderByDescending(o => o.Timestamp)
                        .ToList()
                })

                // Sort flow versions by most recent conversation activity
                .OrderByDescending(o => o.Conversations
                    .Max(m => (DateTimeOffset?)m.Timestamp))
                .AsNoTracking()
                .ToListAsync();

            // Map to DTO
            serviceResponse.Data = flowVersions;

            // Success response
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Archived flow versions retrieved successfully.";
        }
        catch (Exception ex)
        {
            // Log error
            _logger.LogError(ex, "Error retrieving archived flow versions.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<AssistChatAgentDto>> GetChatAgentAsync(Guid flowVersionId)
    {
        var serviceResponse = ServiceResponse<AssistChatAgentDto>.Create("Failed to retrieve chat agent", 500);

        try
        {
            var accessibleFlowVersionIds = await _resourceUserAccessService.GetAccessibleResourceIdsAsync(
                _userId,
                ResourceTypeEnum.FlowVersion,
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.Edit,
                ResourceAccessTypeEnum.View);

            // IMPORTANT NOTE: the lookup bypasses the global Tenant/Space filter because a flow version ID
            // is globally unique within a tenant and the conversation stamps the caller's space, so an agent
            // from another space must still resolve. Tenant scope is re-applied manually; only space is bypassed.
            var tenantId = _currentTenantService.CurrentTenantId;

            var flowVersion = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w =>
                    w.Id == flowVersionId &&
                    w.TenantId == tenantId &&
                    w.Flow.Type == FlowTypesEnum.ChatAgent &&
                    w.IsPublished &&
                    !w.IsArchived &&
                    (w.IsTenantWideAccess || w.CreatedByUserId == _userId || accessibleFlowVersionIds.Contains(w.Id)))
                .IgnoreQueryFilters()
                .Select(s => new
                {
                    s.Id,
                    Name = s.Flow != null ? s.Flow.Name : string.Empty,
                    Description = s.Flow != null ? s.Flow.Description : null,
                    s.ReactFlowObject,
                    HistoryReactFlowObject = s.FlowVersionHistories
                        .OrderByDescending(h => h.CreatedOn)
                        .Select(h => h.ReactFlowObject)
                        .FirstOrDefault(),
                })
                .FirstOrDefaultAsync();

            if (flowVersion == null)
            {
                _logger.LogWarning(
                    "Chat agent not found or not accessible. FlowVersionId: {Id}, UserId: {UserId}",
                    flowVersionId,
                    _userId);

                return serviceResponse.Update("Chat agent not found", 404);
            }

            var (provider, model) = ChatAgentGraphHelpers.GetChatAgentModel(flowVersion.ReactFlowObject);
            var defaultActions = AssistChatHelpers.GetChatDefaultActions(
                flowVersion.HistoryReactFlowObject,
                flowVersion.ReactFlowObject);

            var chatAgent = new AssistChatAgentDto
            {
                FlowVersionId = flowVersion.Id,
                Name = flowVersion.Name,
                Description = flowVersion.Description,
                ModelProvider = provider,
                ModelId = model,
                DefaultActions = defaultActions,
            };

            serviceResponse.Data = chatAgent;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Chat agent retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving chat agent. FlowVersionId: {Id}", flowVersionId);
        }

        return serviceResponse;
    }

    // Updates a flow version.
    public async Task<ServiceResponse<AssistChatDto>> UpdateFlowVersionAsync(AssistChatDto assistChatDto)
    {
        // Initialize response object
        var serviceResponse = new ServiceResponse<AssistChatDto>
        {
            Data = null,
            Message = "Failed to update flow version. Please try again."
        };

        try
        {
            // Fetch existing flow version by Id (condition check)
            var existingFlowVersion = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w => w.Id == assistChatDto.Id)
                .FirstOrDefaultAsync();

            // Check if flow version exists
            if (existingFlowVersion == null)
            {
                // Log failure case
                _logger.LogWarning(
                    "Flow version not found. FlowVersionId: {Id}",
                    assistChatDto.Id
                );

                serviceResponse.Message = "Flow version not found.";
                return serviceResponse;
            }

            if (!existingFlowVersion.IsArchived && assistChatDto.IsArchived)
            {
                await _resourceFlowAccessService.DeleteFlowAccessesIfArchivedAsync(existingFlowVersion.FlowId, existingFlowVersion.Id);
            }

            // Update fields (assignment / state update)
            existingFlowVersion.IsArchived = assistChatDto.IsArchived;

            // Set audit field
            existingFlowVersion.LastModifiedByUserId = _userId;

            // Mark entity as updated
            _unitOfWork.FlowVersionRepo.Update(existingFlowVersion);

            // Save changes (condition check)
            if (!await _unitOfWork.SaveAsync())
            {
                // Log failure if DB save fails
                _logger.LogWarning(
                    "Save failed while updating flow version. FlowVersionId: {Id}",
                    assistChatDto.Id
                );

                return serviceResponse;
            }

            // Map updated entity to DTO
            serviceResponse.Data = existingFlowVersion.Adapt<AssistChatDto>();

            // Success response
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Flow version updated successfully.";
        }
        catch (Exception ex)
        {
            // Log unexpected exception with context
            _logger.LogError(
                ex,
                "Error updating flow version. FlowVersionId: {Id}",
                assistChatDto.Id
            );
        }

        return serviceResponse;
    }

    private static bool GetCallRecording(IEnumerable<FlowVersionHistory> histories) =>
        VoiceAgentGraphHelpers.GetCallRecording(
            histories
                .OrderByDescending(history => history.CreatedOn)
                .Select(history => history.ReactFlowObject)
                .FirstOrDefault() ?? string.Empty);

    private static bool GetCallRecordingConsentRequired(IEnumerable<FlowVersionHistory> histories) =>
        VoiceAgentGraphHelpers.GetCallRecordingConsentRequired(
            histories
                .OrderByDescending(history => history.CreatedOn)
                .Select(history => history.ReactFlowObject)
                .FirstOrDefault() ?? string.Empty);
}