using WorkspaceAPIs.Features.Chats.AdminAssistChat.Helpers;
using WorkspaceAPIs.Features.VoiceSessions;
using WorkspaceAPIs.Features.VoiceSessions.DTOs;
using WorkspaceAPIs.Features.VoiceSessions.Helpers;
using WorkspaceAPIs.Features.VoiceSessions.Service;

namespace WorkspaceAPIs.Services;

public class AdminConversationService : IAdminConversationService
{
    private readonly ILogger<AdminConversationService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IAzureBlobStorageService _blobStorageService;
    private readonly TenantDbContext _tenantDbContext;
    private readonly EnvironmentConfig _environmentConfig;

    public AdminConversationService(
        ILogger<AdminConversationService> logger,
        IUnitOfWork unitOfWork,
        IAzureBlobStorageService blobStorageService,
        TenantDbContext tenantDbContext,
        EnvironmentConfig environmentConfig)
    {
        _logger = logger;
        _unitOfWork = unitOfWork;
        _blobStorageService = blobStorageService;
        _tenantDbContext = tenantDbContext;
        _environmentConfig = environmentConfig;
    }

    // Retrieves conversations (active or archived) for admin view based on date filters.
    public async Task<ServiceResponse<IEnumerable<AdminConversationDto>>> GetAdminConversationsAsync(ConversationFilterDto conversationFilterDto)
    {
        // Default response in case of failure
        var serviceResponse = new ServiceResponse<IEnumerable<AdminConversationDto>>
        {
            Data = null,
            Message = "Unable to retrieve conversations at this time."
        };

        try
        {
            // Apply default range (last 7 days) if no dates are provided
            if (!conversationFilterDto.StartDate.HasValue || !conversationFilterDto.EndDate.HasValue)
            {
                conversationFilterDto.StartDate = DateTimeOffset.UtcNow.AddDays(-6);
                conversationFilterDto.EndDate = DateTimeOffset.UtcNow;
            }

            // Resolve archive scope; non-archived includes every terminal status
            var isArchived = conversationFilterDto.IsArchived;

            var earliestReadable = HistoryRetentionHelpers.GetEarliestReadableDate(_environmentConfig);

            // Fetch conversations with related entities within the date range
            // IMPORTANT NOTE: the mapping profile drops redacted rows through an in-memory
            // helper that reads JsonDocument, so EF cannot translate the projection; the
            // entities are materialized first and mapped after.
            var conversations = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    (isArchived
                        ? w.Status == ConversationStatusEnum.Archived
                        : w.Status != ConversationStatusEnum.Archived) &&
                    w.CreatedOn >= earliestReadable &&
                    w.CreatedOn.Date >= conversationFilterDto.StartDate.Value.Date &&
                    w.CreatedOn.Date <= conversationFilterDto.EndDate.Value.Date &&

                    // User, FlowVersion, and Channel filter (optional)
                    (conversationFilterDto.UserIds == null || !conversationFilterDto.UserIds.Any() || conversationFilterDto.UserIds.Contains(w.UserId)) &&
                    (conversationFilterDto.FlowVersionIds == null || !conversationFilterDto.FlowVersionIds.Any() || (w.FlowVersionId != null && conversationFilterDto.FlowVersionIds.Contains(w.FlowVersionId.Value))) &&
                    (conversationFilterDto.Channel == null || w.Channel == conversationFilterDto.Channel)
                )
                .Include(i => i.Messages)
                .Include(i => i.User)
                .Include(i => i.FlowVersion)
                    .ThenInclude(i2 => i2.Flow)
                .AsNoTracking()
                .ToListAsync();

            // Order and return
            serviceResponse.Data = conversations
                .Where(IsInVoiceTestScope)
                .Adapt<List<AdminConversationDto>>()
                .OrderByDescending(o => o.Timestamp)
                .ToList();

            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Conversations retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[GetAdminConversations] Error while retrieving conversations. Archived: {IsArchived}, StartDate: {StartDate}, EndDate: {EndDate}",
                conversationFilterDto.IsArchived,
                conversationFilterDto.StartDate,
                conversationFilterDto.EndDate);
        }

        return serviceResponse;
    }

    // Retrieves all messages for a specific conversation ordered chronologically.
    public async Task<ServiceResponse<AdminConversationMessageDto>> GetMessagesByConversationIdAsync(Guid conversationId)
    {
        // Default response in case of failure
        var serviceResponse = new ServiceResponse<AdminConversationMessageDto>
        {
            Data = null,
            Message = "Unable to retrieve conversation messages."
        };

        try
        {
            // Fetch the conversation with its related entities within the readable history window
            var earliestReadable = HistoryRetentionHelpers.GetEarliestReadableDate(_environmentConfig);
            var conversationMessage = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.CreatedOn >= earliestReadable)
                .Include(i => i.LastModifiedByUser)
                .Include(i => i.Messages)
                .Include(i => i.User)
                .Include(i => i.FlowVersion)
                    .ThenInclude(i2 => i2.Flow)
                .FirstOrDefaultAsync();

            if (conversationMessage is null)
                return serviceResponse.Update("Conversation not found.", 404);

            var dto = conversationMessage.Adapt<AdminConversationMessageDto>();
            dto.RedactionAudit = AdminConversationHelpers.BuildRedactionAudit(conversationMessage.Messages);
            dto.VoiceHistory = BuildVoiceHistory(conversationMessage);
            var voiceCarrier = FindVoiceHistoryCarrier(conversationMessage)?.Metadata;
            dto.VoiceEnd = VoiceHistoryConfigMapper.ReadEnd(voiceCarrier);
            dto.VoiceAnalysis = VoiceHistoryConfigMapper.ReadAnalysis(voiceCarrier);
            // IMPORTANT NOTE: recording metadata is best-effort; a storage failure must not
            // fail the whole transcript fetch.
            try
            {
                var recording = await VoiceRecordingHelpers.ReadRecordingMetadataAsync(
                    _blobStorageService,
                    await VoiceRecordingHelpers.GetTenantContainerNameAsync(
                        _tenantDbContext,
                        conversationMessage.TenantId),
                    conversationMessage.TenantId,
                    conversationMessage.Id);
                dto.RecordingStatus = recording.Status;
            }
            catch (Exception exception)
            {
                _logger.LogWarning(
                    exception,
                    "[GetMessagesByConversationId] Failed to read the voice recording metadata for ConversationId: {ConversationId}",
                    conversationId);
            }

            serviceResponse.Data = dto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Messages retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(
                ex,
                "[GetMessagesByConversationId] Failed to retrieve messages for ConversationId: {ConversationId}",
                conversationId);
        }

        return serviceResponse;
    }

    private static ConversationMessage? FindVoiceHistoryCarrier(Conversation conversation) =>
        conversation.Messages
            .OrderBy(message => message.CreatedOn)
            .FirstOrDefault(message => ConversationRedactionHelpers.IsVoiceHistoryInternal(message.Metadata));

    private static bool IsInVoiceTestScope(Conversation conversation)
    {
        if (conversation.Channel != ConversationChannelEnum.Voice)
            return true;
        // IMPORTANT NOTE: channel and phone rows stay in the admin conversation list; only live Studio rows are hidden here.
        if (conversation.VoiceSource != ConversationVoiceSourceEnum.Studio)
            return true;

        var carrier = FindVoiceHistoryCarrier(conversation);
        if (carrier?.Metadata is null)
            return true;

        var mode = VoiceHistoryMetadata.ReadMode(carrier.Metadata);
        return !string.Equals(mode, VoiceHistoryMetadata.ModeLive, StringComparison.OrdinalIgnoreCase);
    }

    private static VoiceHistorySessionDto? BuildVoiceHistory(Conversation conversation)
    {
        if (conversation.Channel != ConversationChannelEnum.Voice)
            return null;
        if (conversation.VoiceSource != ConversationVoiceSourceEnum.Studio)
            return null;

        var carrier = FindVoiceHistoryCarrier(conversation);
        var session = VoiceHistoryConfigMapper.FromCarrier(carrier?.Metadata);
        if (session is null)
            return new VoiceHistorySessionDto
            {
                SchemaVersion = VoiceHistoryMetadata.SchemaVersion,
                Recorded = false,
                Mode = VoiceHistoryMetadata.ModeNotRecorded,
                Config = null,
            };

        if (string.Equals(session.Mode, VoiceHistoryMetadata.ModeLive, StringComparison.OrdinalIgnoreCase))
            return null;

        return session;
    }
}