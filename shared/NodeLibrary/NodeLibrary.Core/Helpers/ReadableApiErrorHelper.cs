using System.Text.Json;

namespace NodeLibrary.Helpers;

public static class ReadableApiErrorHelper
{
    public static string ReadableApiError(string responseContent, int statusCode, string noun) =>
        ReadDetailValue(responseContent, noun) ?? $"The {noun} API rejected the request (HTTP {statusCode}).";

    private static string? ReadDetailValue(string responseContent, string noun)
    {
        var trimmed = responseContent.Trim();
        if (trimmed.StartsWith("{", StringComparison.Ordinal))
        {
            try
            {
                using var errorDoc = JsonDocument.Parse(trimmed);
                if (errorDoc.RootElement.ValueKind == JsonValueKind.Object &&
                    errorDoc.RootElement.TryGetProperty("detail", out var detail))
                {
                    var message = ReadValue(detail);
                    if (!string.IsNullOrWhiteSpace(message)) return message;
                }
            }
            catch (JsonException) { }
        }
        else if (trimmed.Length > 0 && !trimmed.StartsWith("<", StringComparison.Ordinal))
        {
            return trimmed.Length <= 500 ? trimmed : trimmed[..500];
        }
        return null;
    }

    private static string? ReadValue(JsonElement element) =>
        element.ValueKind switch
        {
            JsonValueKind.String => element.GetString(),
            JsonValueKind.Array => string.Join("; ", element.EnumerateArray().Select(ReadValue).Where(m => !string.IsNullOrWhiteSpace(m))),
            JsonValueKind.Object when element.TryGetProperty("message", out var m) => ReadValue(m),
            JsonValueKind.Object when element.TryGetProperty("detail", out var d) => ReadValue(d),
            JsonValueKind.Object when element.TryGetProperty("error", out var e) => ReadValue(e),
            _ => null
        };
}
