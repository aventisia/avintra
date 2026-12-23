using Microsoft.Extensions.Caching.Memory;
using WorkspaceAPIs.Features.VoiceTelephony.DTOs;
using WorkspaceAPIs.Features.VoiceTelephony.Helpers;
using WorkspaceAPIs.Features.VoiceTelephony.Service;

namespace WorkspaceAPIs.Features.VoiceTelephony;

[Route("assist/voice/telephony")]
[ApiController]
[AllowAnonymous]
public class TwilioVoiceWebhookController : ControllerBase
{
    // IMPORTANT NOTE: Twilio retries a webhook and the accept callback repeats the
    // signature check; the credential lookup must not hit the vault each time. The
    // entry is keyed by credential, not by transfer, so it also refreshes after a
    // vault rotation instead of pinning a revoked token.
    private static readonly MemoryCache AuthTokenCache = new(new MemoryCacheOptions { SizeLimit = 1000 });
    private static readonly TimeSpan AuthTokenCacheLifetime = TimeSpan.FromMinutes(5);
    private const string UnknownNumberMessage = "This number is not connected to an assistant.";

    private readonly IVoiceTelephonyService _voiceTelephonyService;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ILogger<TwilioVoiceWebhookController> _logger;

    public TwilioVoiceWebhookController(
        IVoiceTelephonyService voiceTelephonyService,
        EnvironmentConfig environmentConfig,
        ILogger<TwilioVoiceWebhookController> logger)
    {
        _voiceTelephonyService = voiceTelephonyService;
        _environmentConfig = environmentConfig;
        _logger = logger;
    }

    /// <summary>
    /// Starts the mapped VoiceAgent session or speaks the menu, then hands the call to the media gateway.
    /// </summary>
    [HttpPost("inbound")]
    public async Task<IActionResult> Inbound([FromForm] string? to, [FromForm] string? from)
    {
        // IMPORTANT NOTE: an unknown number and an invalid signature answer with the same
        // TwiML, so an anonymous prober cannot enumerate connected numbers.
        var route = await ResolveSignedInboundRouteAsync(to);
        if (route is null)
            return TwiML(VoiceTelephonyUrls.BuildErrorTwiML(UnknownNumberMessage));

        if (route.FlowId is null)
        {
            if (route.MenuOptions.Count == 0)
                return TwiML(VoiceTelephonyUrls.BuildErrorTwiML(UnknownNumberMessage));

            var actionUrl = VoiceTelephonyUrls.BuildInboundMenuUrl(_environmentConfig, 1);
            return TwiML(VoiceTelephonyUrls.BuildMenuTwiML(
                route.MenuOptions,
                actionUrl,
                isRetry: false,
                welcomeMessage: route.WelcomeMessage));
        }

        return await StartInboundSessionAsync(
            route.TenantId,
            to ?? string.Empty,
            from,
            selectedFlowId: null);
    }

    /// <summary>
    /// Starts the VoiceAgent the caller selected from the menu, retrying one invalid digit.
    /// </summary>
    [HttpPost("inbound/menu")]
    public async Task<IActionResult> InboundMenu(
        [FromForm] string? to,
        [FromForm] string? from,
        [FromForm] string? digits,
        [FromQuery] int? attempt)
    {
        var route = await ResolveSignedInboundRouteAsync(to);
        if (route is null)
            return TwiML(VoiceTelephonyUrls.BuildErrorTwiML(UnknownNumberMessage));

        if (route.FlowId is not null || route.MenuOptions.Count == 0)
            return TwiML(VoiceTelephonyUrls.BuildErrorTwiML(
                "No assistants are available right now."));

        var option = route.MenuOptions.FirstOrDefault(option =>
            string.Equals(option.Digits, digits?.Trim(), StringComparison.Ordinal));
        if (option is null)
        {
            if (Math.Clamp(attempt ?? 1, 1, 2) == 1)
            {
                var retryUrl = VoiceTelephonyUrls.BuildInboundMenuUrl(_environmentConfig, 2);
                return TwiML(VoiceTelephonyUrls.BuildMenuTwiML(
                    route.MenuOptions,
                    retryUrl,
                    isRetry: true,
                    welcomeMessage: route.WelcomeMessage));
            }

            return TwiML(VoiceTelephonyUrls.BuildErrorTwiML(
                "Sorry, we could not understand your selection. Goodbye."));
        }

        return await StartInboundSessionAsync(
            route.TenantId,
            to ?? string.Empty,
            from,
            option.FlowId);
    }

    /// <summary>
    /// Starts the published VoiceAgent session for an answered outbound call.
    /// </summary>
    [HttpPost("answer/{outboundToken}")]
    public async Task<IActionResult> Answer(string outboundToken)
    {
        var outboundCallToken = VoiceStreamTokenHelper.ValidateOutboundCallToken(
            _environmentConfig,
            outboundToken);
        if (outboundCallToken is null)
            return PlainTextError(401, "Outbound call token is invalid.");

        if (!await IsSignedByTwilioAsync(outboundCallToken.TenantId))
            return PlainTextError(403, "Twilio signature is invalid.");

        var sessionResponse = await _voiceTelephonyService.StartOutboundCallAsync(
            outboundCallToken,
            HttpContext.RequestAborted);
        if (sessionResponse.StatusCode != 200 || sessionResponse.Data is null)
            return TwiML(VoiceTelephonyUrls.BuildErrorTwiML(
                "The assistant is not available right now. Please try again later."));

        var (callerToken, _) = VoiceStreamTokenHelper.CreateCallerToken(
            _environmentConfig,
            outboundCallToken.TenantId,
            sessionResponse.Data.ConversationId,
            sessionResponse.Data.RoomName,
            sessionResponse.Data.CallerIdentity);
        return TwiML(VoiceTelephonyUrls.BuildCallerConnectTwiML(_environmentConfig, callerToken));
    }

    /// <summary>
    /// Speaks the briefing and asks the human to accept or decline the transfer.
    /// </summary>
    [HttpPost("briefing/{transferToken}")]
    public async Task<IActionResult> Briefing(string transferToken)
    {
        var telephonyToken = VoiceStreamTokenHelper.ValidateTransferToken(_environmentConfig, transferToken);
        if (telephonyToken is null)
            return PlainTextError(401, "Transfer token is invalid.");

        if (!await IsSignedByTwilioAsync(telephonyToken.TenantId))
            return PlainTextError(403, "Twilio signature is invalid.");

        return TwiML(_voiceTelephonyService.BuildBriefingTwiML(telephonyToken, transferToken));
    }

    /// <summary>
    /// Bridges a human who pressed 1 to the media gateway, or declines and hangs up.
    /// </summary>
    [HttpPost("accept/{transferToken}")]
    public async Task<IActionResult> Accept(string transferToken, [FromForm] string? digits)
    {
        var telephonyToken = VoiceStreamTokenHelper.ValidateTransferToken(_environmentConfig, transferToken);
        if (telephonyToken is null)
            return PlainTextError(401, "Transfer token is invalid.");

        if (!await IsSignedByTwilioAsync(telephonyToken.TenantId))
            return PlainTextError(403, "Twilio signature is invalid.");

        return TwiML(_voiceTelephonyService.BuildAcceptTwiML(telephonyToken, transferToken, digits));
    }

    /// <summary>
    /// Records the Twilio call lifecycle for diagnostics.
    /// </summary>
    [HttpPost("status/{transferToken}")]
    public async Task<IActionResult> Status(string transferToken, [FromForm] string? callStatus)
    {
        var telephonyToken = VoiceStreamTokenHelper.ValidateTransferToken(_environmentConfig, transferToken);
        if (telephonyToken is null)
            return PlainTextError(401, "Transfer token is invalid.");

        if (!await IsSignedByTwilioAsync(telephonyToken.TenantId))
            return PlainTextError(403, "Twilio signature is invalid.");

        var callStatusText = (callStatus ?? string.Empty).ReplaceLineEndings(string.Empty);
        _logger.LogInformation(
            "Twilio transfer status {CallStatus} for transfer {TransferId}.",
            callStatusText,
            telephonyToken.TransferId);
        return Ok();
    }

    private async Task<IActionResult> StartInboundSessionAsync(
        Guid tenantId,
        string to,
        string? from,
        Guid? selectedFlowId)
    {
        var sessionResponse = await _voiceTelephonyService.StartInboundCallAsync(
            to,
            selectedFlowId,
            from,
            tenantId,
            HttpContext.RequestAborted);
        if (sessionResponse.StatusCode != 200 || sessionResponse.Data is null)
        {
            _logger.LogWarning(
                "Inbound phone session did not start. status={StatusCode} message={Message}",
                sessionResponse.StatusCode,
                sessionResponse.Message);
            return TwiML(VoiceTelephonyUrls.BuildErrorTwiML(
                "The assistant is not available right now. Please try again later."));
        }

        var (callerToken, _) = VoiceStreamTokenHelper.CreateCallerToken(
            _environmentConfig,
            tenantId,
            sessionResponse.Data.ConversationId,
            sessionResponse.Data.RoomName,
            sessionResponse.Data.CallerIdentity);
        return TwiML(VoiceTelephonyUrls.BuildCallerConnectTwiML(_environmentConfig, callerToken));
    }

    private async Task<InboundPhoneNumberDto?> ResolveSignedInboundRouteAsync(string? to)
    {
        var routeResponse = await _voiceTelephonyService.ResolveInboundPhoneNumberAsync(
            to ?? string.Empty,
            HttpContext.RequestAborted);
        if (routeResponse.StatusCode != 200 || routeResponse.Data is null)
            return null;

        return await IsSignedByTwilioAsync(routeResponse.Data.TenantId)
            ? routeResponse.Data
            : null;
    }

    private async Task<bool> IsSignedByTwilioAsync(Guid tenantId)
    {
        var authToken = await GetTwilioAuthTokenAsync(tenantId);
        var signature = Request.Headers[TwilioSignatureHelper.SignatureHeader].FirstOrDefault();
        return TwilioSignatureHelper.IsValid(
            Request,
            authToken ?? string.Empty,
            signature,
            _environmentConfig.VoiceTelephonyPublicBaseUrl);
    }

    private async Task<string?> GetTwilioAuthTokenAsync(Guid tenantId)
    {
        var cacheKey = tenantId.ToString("N");
        if (AuthTokenCache.TryGetValue(cacheKey, out string? cached))
            return cached;

        var authToken = await _voiceTelephonyService.GetTwilioAuthTokenAsync(
            tenantId,
            HttpContext.RequestAborted);
        if (!string.IsNullOrWhiteSpace(authToken))
            AuthTokenCache.Set(cacheKey, authToken, new MemoryCacheEntryOptions
            {
                AbsoluteExpirationRelativeToNow = AuthTokenCacheLifetime,
                Size = 1,
            });
        return authToken;
    }

    private IActionResult TwiML(string xml) => Content(xml, "application/xml");

    private IActionResult PlainTextError(int statusCode, string message) =>
        new ContentResult
        {
            StatusCode = statusCode,
            Content = message,
            ContentType = "text/plain",
        };
}
