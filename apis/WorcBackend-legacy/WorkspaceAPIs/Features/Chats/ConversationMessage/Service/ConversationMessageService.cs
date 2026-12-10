namespace WorkspaceAPIs.Services;

public class ConversationMessageService : IConversationMessageService
{
    private readonly ILogger<ConversationMessageService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly Guid _userId;

    public ConversationMessageService(
        ILogger<ConversationMessageService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        IResourceUserAccessService resourceUserAccessService)
    {
        // Extract current user ID from HTTP context claims
        // Fallback to empty GUID if not available (prevents null issues)
        _userId = Guid.Parse(
            httpContextAccessor.HttpContext?.User?.FindFirstValue("uid")
            ?? Guid.Empty.ToString()
        );

        _logger = logger;
        _unitOfWork = unitOfWork;
        _resourceUserAccessService = resourceUserAccessService;
    }

    // Sends a message in an existing conversation.
    public async Task<ServiceResponse<ConversationMessageDto>> SendMessageAsync(ConversationMessageDto conversationMessageDto)
    {
        // Initialize response with default failure state
        var serviceResponse = new ServiceResponse<ConversationMessageDto>
        {
            Data = null,
            Message = "Failed to send message. Please try again."
        };

        try
        {
            // Validate input
            if (conversationMessageDto == null || string.IsNullOrWhiteSpace(conversationMessageDto.Content))
            {
                _logger.LogWarning(
                    "[SendMessage] Invalid request payload. UserId: {UserId}", _userId);

                serviceResponse.Message = "Invalid message request.";
                return serviceResponse;
            }

            // Validate required identifiers
            if (conversationMessageDto.FlowVersionId == Guid.Empty || conversationMessageDto.ConversationId == Guid.Empty)
            {
                _logger.LogWarning(
                    "[SendMessage] Invalid FlowVersionId or ConversationId. UserId: {UserId}",
                    _userId);

                serviceResponse.Message = "Invalid request. FlowVersionId or ConversationId is invalid.";
                return serviceResponse;
            }

            // Validate FlowVersion exists and is accessible
            var flowVersion = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w =>
                    w.Id == conversationMessageDto.FlowVersionId &&
                    (w.Flow.Type == FlowTypesEnum.ChatAgent || w.Flow.Type == FlowTypesEnum.VoiceAgent) &&
                    w.IsPublished
                )
                .SingleOrDefaultAsync();

            // Validate FlowVersion existence
            if (flowVersion == null)
            {
                _logger.LogWarning(
                    "[CreateConversation] FlowVersion not found or not valid. FlowVersionId: {FlowVersionId}, UserId: {UserId}",
                    conversationMessageDto.FlowVersionId,
                    _userId);

                serviceResponse.Message = "Invalid or inaccessible flow version.";
                return serviceResponse;
            }

            // Validate that the current user owns the flow version, has tenant-wide access,
            // or has been explicitly granted access through ResourceUserAccess.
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
                    "[SendMessage] Unauthorized access attempt. FlowVersionId: {FlowVersionId}, UserId: {UserId}",
                    conversationMessageDto.FlowVersionId,
                    _userId);

                serviceResponse.Message = "Invalid or inaccessible flow version.";
                return serviceResponse;
            }

            // Fetch conversation ensuring it belongs to the current user
            var conversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.Id == conversationMessageDto.ConversationId &&
                    w.UserId == _userId)
                .SingleOrDefaultAsync();

            // Check if ConversationId is empty or default
            var isNewConversationRequest =
                conversationMessageDto.ConversationId == Guid.Empty;

            // CASE 1: Create new conversation (no ID provided)
            if (isNewConversationRequest && conversation == null)
            {
                conversation = new Conversation
                {
                    FlowVersionId = conversationMessageDto.FlowVersionId,
                    Status = ConversationStatusEnum.Active,
                    UserId = _userId,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId
                };

                await _unitOfWork.ConversationRepo.InsertAsync(conversation);

                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("[SendMessage] Failed to create conversation. UserId: {UserId}", _userId);

                    return serviceResponse;
                }

                // Assign new conversation ID back to DTO
                conversationMessageDto.ConversationId = conversation.Id;
            }

            // CASE 2: ConversationId provided but not found → invalid
            if (!isNewConversationRequest && conversation == null)
            {
                _logger.LogWarning(
                    "[SendMessage] Invalid ConversationId. Conversation not found. ConversationId: {ConversationId}, UserId: {UserId}",
                    conversationMessageDto.ConversationId,
                    _userId);

                serviceResponse.Message = "Invalid conversation. Please verify the ConversationId and try again.";
                return serviceResponse;
            }

            // Trim all string properties in the DTO (e.g., remove leading/trailing spaces)
            conversationMessageDto = TrimDtoStringPropsUtil.TrimDtoStringProps(conversationMessageDto);

            // Create new message entity
            var message = conversationMessageDto.Adapt<ConversationMessage>();

            // Insert message into repository
            await _unitOfWork.ConversationMessageRepo.InsertAsync(message);

            // Persist changes
            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError(
                    "[SendMessage] Failed to persist message. ConversationId: {ConversationId}, UserId: {UserId}",
                    conversation.Id,
                    _userId);

                return serviceResponse;
            }

            // TODO: Integrate external web API response generation here
            // Steps:
            // 1. Fetch recent conversation messages
            // 2. Prepare request payload (conversation + messages)
            // 3. Send HTTP request to external service endpoint
            // 4. Receive/stream response from API
            // 5. Save assistant message with metadata (response info, status, etc.)

            // Map entity to DTO and return success
            serviceResponse.Data = message.Adapt<ConversationMessageDto>();
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Message sent successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[SendMessage] Unexpected error occurred. UserId: {UserId}, ConversationId: {ConversationId}",
                _userId,
                conversationMessageDto?.ConversationId);
        }

        return serviceResponse;
    }

    // Retrieves all messages for a given conversation.
    public async Task<ServiceResponse<IEnumerable<ConversationMessageDto>>> GetMessagesAsync(Guid conversationId)
    {
        // Initialize response with default failure state
        var serviceResponse = new ServiceResponse<IEnumerable<ConversationMessageDto>>
        {
            Data = null,
            Message = "Failed to retrieve messages. Please try again."
        };

        try
        {
            // An unknown or foreign conversation must fail, not look like an empty chat.
            var conversationExists = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .SingleOrDefaultAsync();

            if (conversationExists == null)
            {
                serviceResponse.Message = "Conversation not found.";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            // Fetch messages belonging to the conversation and user
            var messages = await _unitOfWork.ConversationMessageRepo
                .GetByConditionAsync(w =>
                    w.ConversationId == conversationId &&
                    w.Conversation.UserId == _userId)
                .Where(ConversationRedactionHelpers.VisiblePredicate)
                .OrderBy(o => o.CreatedOn)
                .ProjectToType<ConversationMessageDto>()
                .ToListAsync();

            serviceResponse.Data = messages;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Messages retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[GetMessages] Failed for ConversationId {ConversationId}",
                conversationId);
        }

        return serviceResponse;
    }

    // Gets all messages of a shared conversation by its read-only token.
    public async Task<ServiceResponse<IEnumerable<ConversationMessageDto>>> GetSharedMessagesAsync(string shareToken)
    {
        // Initialize response with default failure state
        var serviceResponse = new ServiceResponse<IEnumerable<ConversationMessageDto>>
        {
            Data = null,
            Message = "Failed to retrieve shared messages. Please try again."
        };

        try
        {
            // A blank token never matches
            if (string.IsNullOrWhiteSpace(shareToken))
            {
                serviceResponse.Message = "Shared conversation not found.";
                return serviceResponse;
            }

            // The token authorizes the read; ownership is not required
            var conversationId = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.ShareToken == shareToken)
                .Select(s => (Guid?)s.Id)
                .SingleOrDefaultAsync();

            if (conversationId == null)
            {
                serviceResponse.Message = "Shared conversation not found.";
                return serviceResponse;
            }

            // Fetch messages belonging to the shared conversation
            var messages = await _unitOfWork.ConversationMessageRepo
                .GetByConditionAsync(w => w.ConversationId == conversationId)
                .Where(ConversationRedactionHelpers.VisiblePredicate)
                .OrderBy(o => o.CreatedOn)
                .ProjectToType<ConversationMessageDto>()
                .ToListAsync();

            serviceResponse.Data = messages;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Shared messages retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "[GetSharedMessages] Failed for share token.");
        }

        return serviceResponse;
    }

    // Retrieves the most recent messages for LLM context.
    public async Task<ServiceResponse<IEnumerable<ConversationMessageDto>>> GetRecentMessagesAsync(Guid conversationId, int count)
    {
        // Initialize response with default failure state
        var serviceResponse = new ServiceResponse<IEnumerable<ConversationMessageDto>>
        {
            Data = null,
            Message = "Failed to retrieve recent messages. Please try again."
        };

        try
        {
            // Fetch latest messages in descending order
            var messages = await _unitOfWork.ConversationMessageRepo
                .GetByConditionAsync(w =>
                    w.ConversationId == conversationId &&
                    w.Conversation.UserId == _userId)
                .Where(ConversationRedactionHelpers.VisiblePredicate)
                .OrderByDescending(o => o.CreatedOn)
                .Take(count)
                .ProjectToType<ConversationMessageDto>()
                .ToListAsync();

            serviceResponse.Data = messages;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Recent messages retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[GetRecentMessages] Failed for ConversationId {ConversationId}",
                conversationId);
        }

        return serviceResponse;
    }

    // Searches messages across all user conversations.
    public async Task<ServiceResponse<IEnumerable<SearchConversationMessageDto>>> SearchMessagesAsync(string query)
    {
        // Initialize response with default failure state
        var serviceResponse = new ServiceResponse<IEnumerable<SearchConversationMessageDto>>
        {
            Data = null,
            Message = "Failed to search messages. Please try again."
        };

        try
        {
            // Validate search query
            if (string.IsNullOrWhiteSpace(query))
            {
                _logger.LogWarning(
                    "[SearchMessages] Empty query received. UserId: {UserId}",
                    _userId);

                serviceResponse.Message = "Search query is required.";
                return serviceResponse;
            }

            // Perform search (simple LIKE match)
            var messages = await _unitOfWork.ConversationMessageRepo
                .GetByConditionAsync(w =>
                    w.Conversation.UserId == _userId &&
                    w.Content.Contains(query))
                .Where(ConversationRedactionHelpers.VisiblePredicate)
                .OrderByDescending(o => o.CreatedOn)
                .Include(i => i.Conversation)
                    .ThenInclude(i2 => i2.FlowVersion)
                        .ThenInclude(i3 => i3.Flow)
                .ProjectToType<SearchConversationMessageDto>()
                .ToListAsync();

            serviceResponse.Data = messages;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Search results retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[SearchMessages] Failed. Query: {Query}, UserId: {UserId}",
                query,
                _userId);
        }

        return serviceResponse;
    }

    // Stores the rating on the first assistant row of the turn's reply.
    public async Task<ServiceResponse<bool>> SetFeedbackAsync(Guid conversationId, MessageFeedbackDto feedback)
    {
        var serviceResponse = new ServiceResponse<bool>
        {
            Message = "Couldn't save your feedback. Please try again."
        };

        try
        {
            var rows = await _unitOfWork.ConversationMessageRepo
                .GetByConditionAsync(w =>
                    w.ConversationId == conversationId &&
                    w.Conversation.UserId == _userId)
                .OrderBy(o => o.CreatedOn)
                .ToListAsync();

            WorkspaceAPIs.Entities.ConversationMessage? reply = null;
            var userTurnsSeen = -1;
            foreach (var row in rows)
            {
                if (row.Role == ConversationMessageSenderEnum.User)
                {
                    if (++userTurnsSeen > feedback.UserTurn) break;
                }
                else if (userTurnsSeen == feedback.UserTurn && row.Role == ConversationMessageSenderEnum.Assistant)
                {
                    reply = row;
                    break;
                }
            }

            var metadata = reply?.Metadata is null
                ? new JsonObject()
                : JsonNode.Parse(reply.Metadata.RootElement.GetRawText()) as JsonObject;
            if (reply == null || metadata == null)
            {
                serviceResponse.Message = "That reply wasn't found.";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            metadata["feedback"] = feedback.Rating;
            var updatedMetadata = JsonDocument.Parse(metadata.ToJsonString());
            // IMPORTANT NOTE: only Metadata is written; a full update rewrites Role in enum casing, which the pipeline doesn't read.
            var updated = await _unitOfWork.ConversationMessageRepo
                .GetByConditionAsync(w => w.Id == reply.Id)
                .ExecuteUpdateAsync(setters => setters.SetProperty(m => m.Metadata, updatedMetadata));

            if (updated == 1)
            {
                serviceResponse.Data = true;
                serviceResponse.StatusCode = 200;
                serviceResponse.Message = "Feedback saved.";
            }
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[SetFeedback] Failed for ConversationId {ConversationId}, UserId: {UserId}",
                conversationId,
                _userId);
        }

        return serviceResponse;
    }
}
