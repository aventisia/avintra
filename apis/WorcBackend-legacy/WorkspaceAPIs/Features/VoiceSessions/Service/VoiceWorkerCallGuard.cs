namespace WorkspaceAPIs.Features.VoiceSessions.Service;

/// <summary>Accepts a voice worker credential only while its conversation's call is live.</summary>
public sealed class VoiceWorkerCallGuard : IVoiceWorkerCallGuard
{
    // IMPORTANT NOTE: the worker persists the terminal status first, then posts its last usage, so a call that just ended keeps working briefly.
    private static readonly TimeSpan EndedCallGrace = TimeSpan.FromMinutes(5);

    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;

    public VoiceWorkerCallGuard(IUnitOfWork unitOfWork, ICurrentTenantService currentTenantService)
    {
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
    }

    public Task<bool> IsCallLiveAsync(Guid conversationId, Guid userId)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var liveAfter = DateTimeOffset.UtcNow - EndedCallGrace;

        // IMPORTANT NOTE: the space filter is dropped because the worker's space is not known here, so the query restates tenant isolation itself.
        return _unitOfWork.ConversationRepo
            .GetByConditionAsync(conversation =>
                conversation.Id == conversationId &&
                conversation.TenantId == tenantId &&
                conversation.UserId == userId &&
                conversation.Channel == ConversationChannelEnum.Voice &&
                (conversation.Status == ConversationStatusEnum.Active || conversation.LastModifiedOn >= liveAfter))
            .IgnoreQueryFilters()
            .AnyAsync();
    }
}
