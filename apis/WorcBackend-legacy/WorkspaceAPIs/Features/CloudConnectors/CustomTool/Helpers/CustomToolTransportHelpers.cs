namespace WorkspaceAPIs.Features.CloudConnectors.CustomTool.Helpers;

/// <summary>
/// Sends a custom-tool HTTP request under the 30-second timeout and 5 MB response cap, optionally following up to 5 redirects.
/// </summary>
public static class CustomToolTransportHelpers
{
    private static readonly TimeSpan RequestTimeout = TimeSpan.FromSeconds(30);
    private const long MaxResponseBytes = 5 * 1024 * 1024;
    private const int MaxRedirects = 5;
    private const int BadGatewayStatusCode = 502;
    private const int GatewayTimeoutStatusCode = 504;

    /// <summary>
    /// Sends the proxied request and returns the upstream status code, raw body
    /// text and an error message when the call could not be completed.
    /// </summary>
    public static async Task<(int StatusCode, string Body, string? Error)> SendAsync(
        IHttpClientFactory httpClientFactory,
        ILogger logger,
        string method,
        string requestUrl,
        Dictionary<string, string> headers,
        string? content,
        string contentType,
        bool followRedirects,
        CancellationToken cancellationToken = default)
    {
        // IMPORTANT NOTE: the "CustomTool" client disables auto-redirects; a 3xx must not bypass the base-URL host guardrail, so redirects are followed only by the loop below, which checks every hop.
        var httpClient = httpClientFactory.CreateClient("CustomTool");

        using var timeoutCancellationTokenSource = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeoutCancellationTokenSource.CancelAfter(RequestTimeout);

        var currentUri = new Uri(requestUrl);
        var currentMethod = method;
        var currentHeaders = headers;
        var currentContent = content;
        var redirectsFollowed = 0;

        try
        {
            while (true)
            {
                using var request = BuildRequest(currentMethod, currentUri, currentHeaders, currentContent, contentType);
                using var response = await httpClient.SendAsync(
                    request,
                    HttpCompletionOption.ResponseHeadersRead,
                    timeoutCancellationTokenSource.Token);

                var location = response.Headers.Location;
                if (!followRedirects || !IsRedirectStatus(response.StatusCode) || location is null)
                {
                    return await ReadResponseAsync(response, timeoutCancellationTokenSource.Token);
                }

                if (redirectsFollowed == MaxRedirects)
                {
                    return (BadGatewayStatusCode, string.Empty, $"The upstream API redirected more than {MaxRedirects} times.");
                }

                var target = location.IsAbsoluteUri ? location : new Uri(currentUri, location);
                var refusal = await GetRedirectRefusalAsync(currentUri, target, timeoutCancellationTokenSource.Token);
                if (refusal is not null)
                {
                    return (BadGatewayStatusCode, string.Empty, refusal);
                }

                if (!IsSameOrigin(target, currentUri))
                {
                    currentHeaders = [];
                }

                if (RewritesToGet(response.StatusCode, currentMethod))
                {
                    currentMethod = HttpMethod.Get.Method;
                    currentContent = null;
                }

                currentUri = target;
                redirectsFollowed++;
            }
        }
        catch (OperationCanceledException)
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (timeoutCancellationTokenSource.IsCancellationRequested)
            {
                return (GatewayTimeoutStatusCode, string.Empty, "The upstream API request timed out after 30 seconds.");
            }

            throw;
        }
        catch (Exception ex) when (ex is HttpRequestException or System.IO.IOException)
        {
            // IMPORTANT NOTE: a redirect address can carry secrets such as a one-time content key, so a redirected hop is logged by host only.
            var safeTarget = redirectsFollowed == 0
                ? currentUri.GetLeftPart(UriPartial.Path)
                : currentUri.Host;
            logger.LogWarning(ex, "The upstream API request failed for {Url}.", safeTarget);
            return (BadGatewayStatusCode, string.Empty, "The upstream API request failed.");
        }
    }

    private static HttpRequestMessage BuildRequest(
        string method,
        Uri uri,
        Dictionary<string, string> headers,
        string? content,
        string contentType)
    {
        var request = new HttpRequestMessage(new HttpMethod(method), uri);
        foreach (var header in headers)
        {
            request.Headers.TryAddWithoutValidation(header.Key, header.Value);
        }

        if (content is not null)
        {
            request.Content = new StringContent(content, Encoding.UTF8, contentType);
        }

        return request;
    }

    private static async Task<(int StatusCode, string Body, string? Error)> ReadResponseAsync(
        HttpResponseMessage response,
        CancellationToken cancellationToken)
    {
        await using var responseStream = await response.Content.ReadAsStreamAsync(cancellationToken);
        var buffer = new System.IO.MemoryStream();
        var readBuffer = new byte[8192];
        int read;
        while ((read = await responseStream.ReadAsync(readBuffer.AsMemory(), cancellationToken)) > 0)
        {
            if (buffer.Length + read > MaxResponseBytes)
            {
                return (BadGatewayStatusCode, string.Empty, "The upstream API response exceeded the 5 MB limit.");
            }

            buffer.Write(readBuffer, 0, read);
        }

        var body = Encoding.UTF8.GetString(buffer.ToArray());
        return ((int)response.StatusCode, body, null);
    }

    private static bool IsRedirectStatus(System.Net.HttpStatusCode statusCode) =>
        statusCode is System.Net.HttpStatusCode.MovedPermanently
            or System.Net.HttpStatusCode.Found
            or System.Net.HttpStatusCode.SeeOther
            or System.Net.HttpStatusCode.TemporaryRedirect
            or System.Net.HttpStatusCode.PermanentRedirect;

    private static bool RewritesToGet(System.Net.HttpStatusCode statusCode, string method) =>
        statusCode is System.Net.HttpStatusCode.MovedPermanently
            or System.Net.HttpStatusCode.Found
            or System.Net.HttpStatusCode.SeeOther &&
        method.ToUpperInvariant() is "POST" or "PUT" or "PATCH" or "DELETE";

    private static bool IsSameOrigin(Uri first, Uri second) =>
        first.Scheme == second.Scheme
        && first.Port == second.Port
        && string.Equals(first.Host, second.Host, StringComparison.OrdinalIgnoreCase);

    private static async Task<string?> GetRedirectRefusalAsync(
        Uri current,
        Uri target,
        CancellationToken cancellationToken)
    {
        if (target.Scheme is not ("http" or "https"))
        {
            return "A redirect to a non-http(s) address was refused.";
        }

        if (current.Scheme == Uri.UriSchemeHttps && target.Scheme == Uri.UriSchemeHttp)
        {
            return "A redirect from https to http was refused.";
        }

        return await CustomToolUrlHelpers.IsPublicHostAsync(target, cancellationToken)
            ? null
            : "A redirect to a non-public or unresolvable address was refused.";
    }
}
