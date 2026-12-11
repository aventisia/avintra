namespace WorkspaceAPIs.Services;

public class PublishProgressService : IPublishProgressService
{
    private readonly IHubContext<FlowExecutionHub> _hubContext;
    private readonly ILogger<PublishProgressService> _logger;

    public PublishProgressService(
        IHubContext<FlowExecutionHub> hubContext,
        ILogger<PublishProgressService> logger)
    {
        _hubContext = hubContext;
        _logger = logger;
    }

    /// <inheritdoc />
    public async Task ReportAsync(Guid userId, Guid flowVersionId, string phase, string? group, string state, string? message = null, IReadOnlyList<string>? groups = null)
    {
        try
        {
            await _hubContext.Clients
                .Group($"user_{userId}")
                .SendAsync("PublishProgress", new
                {
                    FlowVersionId = flowVersionId,
                    Phase = phase,
                    Group = group,
                    State = state,
                    Message = message,
                    Groups = groups,
                    Timestamp = DateTimeOffset.UtcNow
                });
        }
        catch (Exception ex)
        {
            // Progress is informational only: never fail a publish because the channel is down.
            _logger.LogWarning(ex, "Failed to send publish progress for flow version {FlowVersionId}.", flowVersionId);
        }
    }
}
