using System.Net;
using WorkspaceAPIs.Features.CloudConnectors.CustomTool.Helpers;

namespace WorkspaceAPIs.Features.CloudConnectors.M365.Outlook.Helpers;

/// <summary>
/// Resolves an Outlook connector payload's attachments into Microsoft Graph file attachments.
/// </summary>
public static class OutlookAttachmentHelpers
{
    // IMPORTANT NOTE: Graph rejects an inline send once the whole request passes about 4 MB and Base64
    // adds a third, so the encoded files together are capped at 3 MB, leaving room for the rest.
    private const long MaxEncodedBytes = 3 * 1024 * 1024;

    private const long MaxSourceBytes = MaxEncodedBytes * 3 / 4;

    private const int MaxRedirects = 5;

    private const string DownloadFailed = "URL could not be downloaded";

    private const string TooLarge = "exceeds the 3 MB inline attachment limit";

    private const string GuardMessage =
        "Attachments could not be sent: every attachment must be an object with 'fileName' and 'content' values. No email was sent.";

    // IMPORTANT NOTE: redirects are followed by hand so every hop passes the same policy, and the
    // handler pins each connection to a public address so a private one is never reached.
    private static readonly HttpClient AttachmentHttpClient =
        new(CustomToolHttpHandlerFactory.Create()) { Timeout = TimeSpan.FromSeconds(30) };

    /// <summary>
    /// Builds the Graph file attachments for a payload's optional attachments input.
    /// </summary>
    public static async Task<List<Dictionary<string, object>>> BuildGraphAttachmentsAsync(
        Dictionary<string, object> payload)
    {
        var rawValue = CloudConnectionPayloadUtil.GetPayloadValue(payload, "attachments");

        if (rawValue == null)
            return new List<Dictionary<string, object>>();

        var attachments = new List<Dictionary<string, object>>();
        long encodedBytes = 0;

        foreach (var item in EnumerateItems(AsAttachmentJson(rawValue)))
        {
            var fields = ReadFields(item) ?? throw new OutlookConnectorException(GuardMessage);
            var fileName = FirstNonBlank(fields, "fileName", "name");
            var content = FirstNonBlank(fields, "content", "contentBytes");

            if (string.IsNullOrWhiteSpace(fileName) || string.IsNullOrWhiteSpace(content))
                throw new OutlookConnectorException(GuardMessage);

            var fileBytes = await ReadContentAsync(fileName, content, FirstNonBlank(fields, "contentSource"));
            var encodedContent = Convert.ToBase64String(fileBytes);

            encodedBytes += encodedContent.Length;

            if (encodedBytes > MaxEncodedBytes)
                throw AttachmentFailure(fileName, TooLarge);

            // IMPORTANT NOTE: Graph needs the literal "@odata.type" key, which Newtonsoft only keeps on a
            // dictionary; an anonymous property named odata_type serializes without the "@" and is rejected.
            attachments.Add(new Dictionary<string, object>
            {
                ["@odata.type"] = "#microsoft.graph.fileAttachment",
                ["name"] = fileName,
                ["contentType"] = FirstNonBlank(fields, "contentType") ?? "application/octet-stream",
                ["contentBytes"] = encodedContent
            });
        }

        return attachments;
    }

    /// <summary>
    /// Throws when a Graph response reports a failed request.
    /// </summary>
    public static void ThrowIfGraphFailure(JsonDocument? result, string message)
    {
        if (result == null || TryGetGraphFailure(result, out _))
            throw new OutlookConnectorException(message);
    }

    /// <summary>
    /// Reads the failure envelope the Graph helper returns for a rejected request.
    /// </summary>
    public static bool TryGetGraphFailure(JsonDocument? result, out string? error)
    {
        error = null;

        if (result == null ||
            result.RootElement.ValueKind != JsonValueKind.Object ||
            !result.RootElement.TryGetProperty("statusCode", out var statusCode) ||
            statusCode.ValueKind != JsonValueKind.Number ||
            statusCode.GetInt32() < 400)
        {
            return false;
        }

        if (result.RootElement.TryGetProperty("error", out var detail) &&
            detail.ValueKind == JsonValueKind.String)
        {
            error = detail.GetString();
        }

        return true;
    }

    private static async Task<byte[]> ReadContentAsync(string fileName, string content, string? contentSource)
    {
        if (string.Equals(contentSource, "url", StringComparison.OrdinalIgnoreCase))
        {
            var (downloaded, reason) = await DownloadAsync(content);

            return downloaded ?? throw AttachmentFailure(fileName, reason);
        }

        try
        {
            var comma = content.IndexOf(',');

            return Convert.FromBase64String(comma < 0 ? content : content[(comma + 1)..]);
        }
        catch (FormatException)
        {
            throw AttachmentFailure(fileName, "not valid Base64");
        }
    }

    private static async Task<(byte[]? Bytes, string Reason)> DownloadAsync(string url)
    {
        if (!Uri.TryCreate(url, UriKind.Absolute, out var currentUri) || !IsAllowedUri(currentUri))
            return (null, DownloadFailed);

        try
        {
            for (var redirects = 0; ; redirects++)
            {
                using var response = await AttachmentHttpClient.GetAsync(
                    currentUri,
                    HttpCompletionOption.ResponseHeadersRead);

                if (IsRedirect(response.StatusCode))
                {
                    if (redirects >= MaxRedirects || response.Headers.Location == null)
                        return (null, DownloadFailed);

                    currentUri = new Uri(currentUri, response.Headers.Location);

                    if (!IsAllowedUri(currentUri))
                        return (null, DownloadFailed);

                    continue;
                }

                if (!response.IsSuccessStatusCode)
                    return (null, DownloadFailed);

                if (response.Content.Headers.ContentLength > MaxSourceBytes)
                    return (null, TooLarge);

                await using var stream = await response.Content.ReadAsStreamAsync();
                using var buffer = new MemoryStream();
                var chunk = new byte[81920];
                int read;

                while ((read = await stream.ReadAsync(chunk)) > 0)
                {
                    if (buffer.Length + read > MaxSourceBytes)
                        return (null, TooLarge);

                    buffer.Write(chunk, 0, read);
                }

                return (buffer.ToArray(), string.Empty);
            }
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or IOException
            or UriFormatException or InvalidOperationException)
        {
            return (null, DownloadFailed);
        }
    }

    private static bool IsRedirect(HttpStatusCode statusCode) =>
        statusCode is HttpStatusCode.MovedPermanently or HttpStatusCode.Found or HttpStatusCode.SeeOther
            or HttpStatusCode.TemporaryRedirect or HttpStatusCode.PermanentRedirect;

    // IMPORTANT NOTE: the handler pins every connection, so the host is judged at connect time rather
    // than resolved here; this only rejects the schemes and authorities a download must never use.
    private static bool IsAllowedUri(Uri uri) =>
        (uri.Scheme == Uri.UriSchemeHttp || uri.Scheme == Uri.UriSchemeHttps) &&
        string.IsNullOrEmpty(uri.UserInfo) &&
        !string.IsNullOrWhiteSpace(uri.DnsSafeHost);

    private static OutlookConnectorException AttachmentFailure(string fileName, string reason) =>
        new($"Attachment '{fileName}' could not be sent: {reason}. No email was sent.");

    // IMPORTANT NOTE: the Studio JSON editor hands over a raw string when the field was cleared or typed
    // into after a clear, so blank text means "no attachments" and a JSON object or array string is that
    // value; any other text still falls through to the item guard.
    private static object AsAttachmentJson(object value)
    {
        var text = value as string;

        if (value is JsonElement { ValueKind: JsonValueKind.String } stringElement)
        {
            try
            {
                text = stringElement.GetString();
            }
            catch (InvalidOperationException)
            {
                // IMPORTANT NOTE: an unpaired UTF-16 surrogate escape parses as JSON but cannot become
                // a .NET string, so the raw element is left to the item guard instead of the generic handler.
                return value;
            }
        }

        if (text == null)
            return value;

        if (string.IsNullOrWhiteSpace(text))
            return new List<object>();

        try
        {
            using var document = JsonDocument.Parse(text);

            if (document.RootElement.ValueKind is JsonValueKind.Array or JsonValueKind.Object)
                return document.RootElement.Clone();
        }
        catch (System.Text.Json.JsonException)
        {
        }

        return text;
    }

    private static IEnumerable<object?> EnumerateItems(object value)
    {
        if (value is JsonElement element)
        {
            if (element.ValueKind != JsonValueKind.Array)
            {
                yield return element;
                yield break;
            }

            foreach (var item in element.EnumerateArray())
                yield return item;

            yield break;
        }

        if (value is IDictionary<string, object> singleItem)
        {
            yield return singleItem;
            yield break;
        }

        if (value is System.Collections.IEnumerable items && value is not string)
        {
            foreach (var item in items)
                yield return item;

            yield break;
        }

        yield return value;
    }

    private static Dictionary<string, string>? ReadFields(object? item)
    {
        var fields = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

        if (item is JsonElement element)
        {
            if (element.ValueKind != JsonValueKind.Object)
                return null;

            foreach (var property in element.EnumerateObject())
            {
                try
                {
                    if (property.Value.ValueKind == JsonValueKind.String)
                        fields[property.Name] = property.Value.GetString() ?? string.Empty;
                }
                catch (InvalidOperationException)
                {
                    // IMPORTANT NOTE: an unpaired UTF-16 surrogate escape cannot be read as a .NET
                    // string, so the item is unusable and must fail the guard.
                    return null;
                }
            }

            return fields;
        }

        if (item is IDictionary<string, object> dictionary)
        {
            foreach (var entry in dictionary)
                fields[entry.Key] = entry.Value?.ToString() ?? string.Empty;

            return fields;
        }

        return null;
    }

    private static string? FirstNonBlank(Dictionary<string, string> fields, params string[] keys)
    {
        foreach (var key in keys)
        {
            if (fields.TryGetValue(key, out var value) && !string.IsNullOrWhiteSpace(value))
                return value;
        }

        return null;
    }
}

/// <summary>
/// A connector step failure whose message the executor must see instead of a successful step.
/// </summary>
public sealed class OutlookConnectorException(string message) : Exception(message);
