using WorkspaceAPIs.Features.VoiceSessions;
using WorkspaceAPIs.Features.VoiceSessions.DTOs;
using WorkspaceAPIs.Features.VoiceSessions.Service;

namespace WorkspaceAPIs.Controllers;

[Route("assist/voice")]
[ApiController]
[Authorize]
public class VoiceSessionsController : BaseApiController
{
    private readonly IVoiceAgentSettingsResolver _settingsResolver;
    private readonly IVoiceSessionService _voiceSessionService;

    public VoiceSessionsController(
        IVoiceAgentSettingsResolver settingsResolver,
        IVoiceSessionService voiceSessionService)
    {
        _settingsResolver = settingsResolver;
        _voiceSessionService = voiceSessionService;
    }

    /// <summary>
    /// Retrieves safe, resolved settings for a VoiceAgent test or live session.
    /// </summary>
    [HttpGet("settings/{flowVersionId:guid}")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<VoiceAgentSettingsDto>>> GetSettings(
        Guid flowVersionId,
        [FromQuery] string mode = "live")
    {
        if (!Enum.TryParse<VoiceAgentSettingsMode>(mode, true, out var settingsMode))
            return PlainTextError(422, "Voice agent settings mode must be 'test' or 'live'.");

        var isWorkerRequest = User.Identity?.AuthenticationType == AllowVoiceWorkerAttribute.Scheme;
        if (isWorkerRequest)
        {
            // IMPORTANT NOTE: a worker may read only the mode its dispatcher bound it to. A
            // live-session credential must not reach draft settings, while a test-session
            // credential needs the draft its caller is testing.
            var workerMode = User.FindFirstValue("mode");
            if (!string.Equals(
                    workerMode,
                    settingsMode == VoiceAgentSettingsMode.Test ? "test" : "live",
                    StringComparison.OrdinalIgnoreCase))
                return PlainTextError(403, "Voice worker credentials can only read settings for their own session mode.");
        }

        if (!VoiceSessionsHelpers.TryParse(
                Request.Headers[VoiceSessionsHelpers.HeaderName],
                out var variables))
            return PlainTextError(422, "Voice session variables are invalid.");

        // IMPORTANT NOTE: only a live channel session skips the user access check; a test worker
        // resolves the draft for the user who started it, exactly like the browser test request.
        var resolution = isWorkerRequest && settingsMode == VoiceAgentSettingsMode.Live
            ? await _settingsResolver.ResolveAnonymousAsync(
                Guid.TryParse(User.FindFirstValue("tntid"), out var workerTenantId) ? workerTenantId : Guid.Empty,
                Guid.TryParse(User.FindFirstValue("uid"), out var workerUserId) ? workerUserId : Guid.Empty,
                flowVersionId,
                variables,
                HttpContext.RequestAborted)
            : await _settingsResolver.ResolveAsync(
                flowVersionId,
                settingsMode,
                variables,
                HttpContext.RequestAborted);
        if (resolution.Status != VoiceAgentSettingsResolutionStatus.Success || resolution.Settings is null)
        {
            return PlainTextError(
                resolution.ToHttpStatusCode(),
                resolution.Message);
        }

        return ResultHelper(ServiceResponse<VoiceAgentSettingsDto>.Create(
            "Voice agent settings resolved.",
            200,
            resolution.Settings));
    }

    /// <summary>
    /// Creates one caller-bound LiveKit session for a VoiceAgent.
    /// </summary>
    [HttpPost("sessions")]
    public async Task<ActionResult<ServiceResponse<VoiceSessionDto>>> CreateSession(
        [FromBody] VoiceSessionRequestDto voiceSessionRequestDto)
    {
        return ResultHelper(await _voiceSessionService.CreateSessionAsync(
            voiceSessionRequestDto,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Retrieves a short-lived download URL for one of the caller's voice recordings, or any same-tenant voice recording for an operations manager.
    /// </summary>
    [HttpGet("sessions/{conversationId:guid}/recording")]
    public async Task<ActionResult<ServiceResponse<VoiceRecordingDto>>> GetRecording(Guid conversationId)
    {
        return ResultHelper(await _voiceSessionService.GetRecordingAsync(
            conversationId,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Ends one of the caller's voice sessions.
    /// </summary>
    [HttpPost("sessions/{conversationId:guid}/end")]
    public async Task<ActionResult<ServiceResponse<bool>>> EndSession(Guid conversationId)
    {
        return ResultHelper(await _voiceSessionService.EndSessionAsync(
            conversationId,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Retrieves one caller-owned voice conversation with its history envelope.
    /// </summary>
    [HttpGet("conversations/{conversationId:guid}/history")]
    public async Task<ActionResult<ServiceResponse<VoiceConversationHistoryDto>>> GetHistory(Guid conversationId)
    {
        return ResultHelper(await _voiceSessionService.GetHistoryAsync(
            conversationId,
            HttpContext.RequestAborted));
    }

    /// <summary>
    /// Triggers one best-effort transcript webhook delivery for a worker-bound voice conversation at session end.
    /// </summary>
    [HttpPost("conversations/{conversationId:guid}/transcript-webhook")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<bool>>> DispatchTranscriptWebhook(Guid conversationId)
    {
        var isWorkerRequest = User.Identity?.AuthenticationType == AllowVoiceWorkerAttribute.Scheme;
        if (!isWorkerRequest ||
            !VoiceTranscriptWebhookHelpers.IsWorkerConversationClaimValid(
                User.FindFirstValue("conversation_id"),
                conversationId))
        {
            return PlainTextError(403, "Voice worker credentials can only trigger their own conversation.");
        }

        return ResultHelper(await _voiceSessionService.DispatchTranscriptWebhookAsync(
            conversationId,
            HttpContext.RequestAborted));
    }
}
