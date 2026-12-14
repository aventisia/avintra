using Twilio.Security;

namespace WorkspaceAPIs.Features.VoiceTelephony.Helpers;

/// <summary>
/// Validates Twilio's request signature against the tenant auth token so the anonymous
/// webhook endpoints only accept requests Twilio signed.
/// </summary>
public static class TwilioSignatureHelper
{
    /// <summary>The header carrying the request signature.</summary>
    public const string SignatureHeader = "X-Twilio-Signature";

    /// <summary>
    /// Returns true when the request carries a valid Twilio signature. The URL Twilio signed is
    /// rebuilt from the public base, because nginx rewrites the request path before it arrives.
    /// </summary>
    public static bool IsValid(
        HttpRequest request,
        string authToken,
        string? signature,
        string publicBaseUrl)
    {
        if (string.IsNullOrWhiteSpace(signature) || string.IsNullOrWhiteSpace(authToken))
            return false;

        var parameters = new Dictionary<string, string>();
        if (request.HasFormContentType)
        {
            foreach (var field in request.Form)
                parameters[field.Key] = field.Value.ToString();
        }

        var url = $"{publicBaseUrl.TrimEnd('/')}{request.Path}{request.QueryString}";

        try
        {
            return new RequestValidator(authToken).Validate(url, parameters, signature);
        }
        catch (Exception exception) when (exception is InvalidOperationException or ArgumentException)
        {
            return false;
        }
    }
}
