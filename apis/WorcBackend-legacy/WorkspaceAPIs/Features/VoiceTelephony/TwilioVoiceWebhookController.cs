using Microsoft.Extensions.Caching.Memory;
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
    /// Speaks the briefing and asks the human to accept or decline the transfer.
    /// </summary>
    [HttpPost("briefing/{transferToken}")]
    public async Task<IActionResult> Briefing(string transferToken)
    {
        var telephonyToken = VoiceStreamTokenHelper.ValidateTransferToken(_environmentConfig, transferToken);
        if (telephonyToken is null)
            return PlainTextError(401, "Transfer token is invalid.");

        if (!await IsSignedByTwilioAsync(telephonyToken, transferToken))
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

        if (!await IsSignedByTwilioAsync(telephonyToken, transferToken))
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

        if (!await IsSignedByTwilioAsync(telephonyToken, transferToken))
            return PlainTextError(403, "Twilio signature is invalid.");

        _logger.LogInformation(
            "Twilio transfer status {CallStatus} for token ending {TokenSuffix}.",
            callStatus,
            transferToken.Length > 6 ? transferToken[^6..] : transferToken);
        return Ok();
    }

    private async Task<bool> IsSignedByTwilioAsync(
        VoiceTelephonyToken telephonyToken,
        string transferToken)
    {
        var authToken = await GetTwilioAuthTokenAsync(telephonyToken);
        var signature = Request.Headers[TwilioSignatureHelper.SignatureHeader].FirstOrDefault();
        return TwilioSignatureHelper.IsValid(
            Request,
            authToken ?? string.Empty,
            signature,
            _environmentConfig.VoiceTelephonyPublicBaseUrl);
    }

    private async Task<string?> GetTwilioAuthTokenAsync(VoiceTelephonyToken telephonyToken)
    {
        var cacheKey = $"{telephonyToken.TenantId:N}:{telephonyToken.CredentialName}";
        if (AuthTokenCache.TryGetValue(cacheKey, out string? cached))
            return cached;

        var authToken = await _voiceTelephonyService.GetTwilioAuthTokenAsync(
            telephonyToken.TenantId,
            telephonyToken.CredentialName,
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
