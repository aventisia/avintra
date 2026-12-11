namespace WorkspaceAPIs.Features.VoiceSessions;

/// <summary>
/// Reads and writes the host variable values a public voice channel receives per session.
/// </summary>
public static class VoiceSessionsHelpers
{
    /// <summary>The header that carries host variable values to the settings endpoint.</summary>
    public const string HeaderName = "X-Voice-Variables";

    /// <summary>The maximum serialized size accepted from one caller.</summary>
    public const int MaxPayloadLength = 4096;

    /// <summary>
    /// Parses the serialized variable values, returning false when the header is malformed or oversized.
    /// </summary>
    public static bool TryParse(string? json, out Dictionary<string, string> variables)
    {
        variables = new Dictionary<string, string>(StringComparer.Ordinal);
        if (string.IsNullOrWhiteSpace(json))
            return true;

        if (json.Length > MaxPayloadLength)
            return false;

        try
        {
            var parsed = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, string>>(json);
            if (parsed is null)
                return false;

            foreach (var pair in parsed)
            {
                if (string.IsNullOrWhiteSpace(pair.Key) || pair.Value is null)
                    return false;
                variables[pair.Key] = pair.Value;
            }

            return true;
        }
        catch (System.Text.Json.JsonException)
        {
            return false;
        }
    }

    /// <summary>
    /// Serializes the variable values sent to the settings endpoint.
    /// </summary>
    public static string Serialize(IReadOnlyDictionary<string, string>? variables) =>
        variables is null || variables.Count == 0
            ? string.Empty
            : System.Text.Json.JsonSerializer.Serialize(variables);
}
