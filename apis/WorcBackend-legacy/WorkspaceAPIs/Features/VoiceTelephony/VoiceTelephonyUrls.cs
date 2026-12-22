using System.Security;
using System.Text;
using WorkspaceAPIs.Features.VoiceTelephony.DTOs;

namespace WorkspaceAPIs.Features.VoiceTelephony;

/// <summary>
/// Builds the Twilio-facing media gateway URL and TwiML shared by the phone channel webhooks.
/// </summary>
public static class VoiceTelephonyUrls
{
    /// <summary>Returns the public WebSocket URL of the phone media gateway.</summary>
    public static string BuildMediaStreamUrl(EnvironmentConfig environmentConfig)
    {
        var configuredUrl = environmentConfig.VoiceTelephonyStreamUrl?.Trim();
        if (!string.IsNullOrWhiteSpace(configuredUrl))
            return configuredUrl;

        var host = environmentConfig.AppBaseUrl.Trim().TrimEnd('/');
        var httpsBase = host.StartsWith("http", StringComparison.OrdinalIgnoreCase)
            ? host
            : $"https://{host}";
        var wssBase = httpsBase.StartsWith("https://", StringComparison.OrdinalIgnoreCase)
            ? $"wss://{httpsBase["https://".Length..]}"
            : $"ws://{httpsBase["http://".Length..]}";
        return $"{wssBase}/llmpipeline/api/v2/voice/telephony/stream";
    }

    /// <summary>Builds the TwiML that hands one phone call to the media gateway as the caller.</summary>
    public static string BuildCallerConnectTwiML(EnvironmentConfig environmentConfig, string callerToken) =>
        $"""
        <Response>
          <Connect>
            <Stream url="{SecurityElement.Escape(BuildMediaStreamUrl(environmentConfig))}">
              <Parameter name="token" value="{SecurityElement.Escape(callerToken)}"/>
            </Stream>
          </Connect>
        </Response>
        """;

    /// <summary>Builds the public URL of the inbound menu callback for one attempt.</summary>
    public static string BuildInboundMenuUrl(EnvironmentConfig environmentConfig, int attempt) =>
        $"{environmentConfig.VoiceTelephonyPublicBaseUrl.TrimEnd('/')}/assist/voice/telephony/inbound/menu?attempt={Math.Clamp(attempt, 1, 2)}";

    /// <summary>
    /// Builds the TwiML that speaks the DTMF menu and gathers one digit. A timed-out gather
    /// falls through to the spoken goodbye and a clean hangup.
    /// </summary>
    public static string BuildMenuTwiML(
        IReadOnlyList<InboundMenuOptionDto> options,
        string actionUrl,
        bool isRetry,
        string? welcomeMessage = null)
    {
        var prompt = new StringBuilder(
            isRetry
                ? "Sorry, that option is not available."
                : SpokenWelcomeMessage(welcomeMessage));
        foreach (var option in options)
        {
            prompt.Append($" Press {option.Digits} for {SpokenName(option.FlowName)}.");
        }

        var spokenPrompt = SecurityElement.Escape(prompt.ToString()) ?? string.Empty;
        return $"""
            <Response>
              <Gather input="dtmf" numDigits="1" timeout="8" method="POST" action="{SecurityElement.Escape(actionUrl)}">
                <Say voice="alice">{spokenPrompt}</Say>
              </Gather>
              <Say voice="alice">We did not receive a selection. Goodbye.</Say>
              <Hangup/>
            </Response>
            """;
    }

    /// <summary>Builds the TwiML that speaks one failure message and hangs up cleanly.</summary>
    public static string BuildErrorTwiML(string message) =>
        $"""
        <Response>
          <Say voice="alice">{SecurityElement.Escape(message) ?? string.Empty}</Say>
          <Hangup/>
        </Response>
        """;

    private static string SpokenWelcomeMessage(string? welcomeMessage)
    {
        var value = string.Join(
            " ",
            (welcomeMessage ?? string.Empty).Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
        if (value.Length == 0)
            return "Welcome.";
        return value.Length <= TelephonyMenuHelper.MaxWelcomeMessageLength
            ? value
            : value[..TelephonyMenuHelper.MaxWelcomeMessageLength].TrimEnd();
    }

    private static string SpokenName(string? name)
    {
        var value = name?.Trim() ?? string.Empty;
        if (value.Length == 0)
            return "an assistant";
        return value.Length <= 60 ? value : value[..60].TrimEnd();
    }
}
