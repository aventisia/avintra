using WorkspaceAPIs.Features.VoiceSessions.DTOs;
using WorkspaceAPIs.Features.VoiceWidget.DTOs;
using WorkspaceAPIs.Features.VoiceWidget.Service;

namespace WorkspaceAPIs.Controllers;

[Route("assist/voice/widget")]
[ApiController]
[AllowAnonymous, ApiKeyAuthorize("widgetSession")]
public class VoiceWidgetController : BaseApiController
{
    private readonly IVoiceWidgetService _voiceWidgetService;

    public VoiceWidgetController(IVoiceWidgetService voiceWidgetService)
    {
        _voiceWidgetService = voiceWidgetService;
    }

    /// <summary>
    /// Creates one anonymous widget session for the API key's agent.
    /// </summary>
    [HttpPost("sessions")]
    public async Task<ActionResult<ServiceResponse<VoiceSessionDto>>> CreateSession(
        [FromBody] WidgetVoiceSessionRequestDto widgetVoiceSessionRequestDto)
    {
        if (HttpContext.Items[ApiKeyAuthorizeAttribute.ApiKeyContextItem] is not ApiKey apiKey)
            return PlainTextError(401, "API key is invalid.");

        // IMPORTANT NOTE: the widget runs in an iframe served from this origin, so
        // the embedding page's origin travels in its own header.
        var origin = ApiKeyHelpers.NormalizeOrigin(Request.Headers["X-Widget-Origin"])
            ?? ApiKeyHelpers.NormalizeRequestOrigin(Request.Headers.Origin, Request.Headers.Referer);

        var variables = widgetVoiceSessionRequestDto.Variables is null
            ? null
            : new Dictionary<string, string>(widgetVoiceSessionRequestDto.Variables, StringComparer.Ordinal);

        var serviceResponse = await _voiceWidgetService.CreateSessionAsync(
            apiKey,
            origin,
            variables,
            HttpContext.RequestAborted);
        return ResultHelper(serviceResponse);
    }

    /// <summary>
    /// Ends one widget session after the key, origin, and ownership checks.
    /// </summary>
    [HttpPost("sessions/{conversationId:guid}/end")]
    public async Task<ActionResult<ServiceResponse<bool>>> EndSession(Guid conversationId)
    {
        if (HttpContext.Items[ApiKeyAuthorizeAttribute.ApiKeyContextItem] is not ApiKey apiKey)
            return PlainTextError(401, "API key is invalid.");

        var origin = ApiKeyHelpers.NormalizeOrigin(Request.Headers["X-Widget-Origin"])
            ?? ApiKeyHelpers.NormalizeRequestOrigin(Request.Headers.Origin, Request.Headers.Referer);

        var serviceResponse = await _voiceWidgetService.EndSessionAsync(
            apiKey,
            origin,
            conversationId,
            HttpContext.RequestAborted);
        return ResultHelper(serviceResponse);
    }
}
