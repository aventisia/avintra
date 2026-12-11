using System.Globalization;

namespace WorkspaceAPIs.Helpers;

public static class ApiKeyHelpers
{
    private const string KeyPrefix = "av-";

    /// <summary>
    /// Generates a cryptographically secure API key in the format: av-&lt;key&gt;.
    /// </summary>
    public static string GenerateApiKey()
    {
        var keyBytes = RandomNumberGenerator.GetBytes(64);
        var generatedKey = Convert.ToBase64String(keyBytes)
            .Replace("+", "")
            .Replace("/", "")
            .Replace("=", "");
        return $"{KeyPrefix}{generatedKey}";
    }

    /// <summary>
    /// Computes the SHA256 hash of a plain API key, returned as a lowercase hex string.
    /// </summary>
    public static string HashApiKey(string plainKey)
    {
        var bytes = SHA256.HashData(Encoding.UTF8.GetBytes(plainKey));
        return Convert.ToHexString(bytes).ToLowerInvariant();
    }

    /// <summary>
    /// Builds a masked prefix for display from a plain API key (6 visible chars + "...").
    /// </summary>
    public static string BuildKeyPrefix(string plainApiKey)
    {
        return plainApiKey.Length > 6 ? plainApiKey[..6] + "..." : plainApiKey;
    }

    /// <summary>
    /// Validates that the supplied string is a workspace API key. The key does not embed the
    /// tenant ID; the caller validates it against the stored tenant separately.
    /// </summary>
    public static bool IsValidApiKeyFormat(string plainApiKey)
    {
        return !string.IsNullOrWhiteSpace(plainApiKey) && plainApiKey.StartsWith(KeyPrefix, StringComparison.Ordinal);
    }

    /// <summary>
    /// Returns the lowercase scheme, host, and port of one absolute browser origin, or null when invalid.
    /// </summary>
    public static string? NormalizeOrigin(string? origin)
    {
        if (string.IsNullOrWhiteSpace(origin))
            return null;

        var trimmed = origin.Trim().TrimEnd('/');
        if (!Uri.TryCreate(trimmed, UriKind.Absolute, out var uri))
            return null;
        if (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps)
            return null;
        if (uri.PathAndQuery.Length > 1 || uri.Fragment.Length > 0 || !string.IsNullOrEmpty(uri.UserInfo))
            return null;

        var authority = uri.GetLeftPart(UriPartial.Authority).ToLowerInvariant();
        var defaultPort = uri.Scheme == Uri.UriSchemeHttps ? ":443" : ":80";
        return authority.EndsWith(defaultPort, StringComparison.Ordinal)
            ? authority[..^defaultPort.Length]
            : authority;
    }

    /// <summary>
    /// Normalizes a widget origin allowlist, returning false when one origin is not a bare http(s) origin.
    /// </summary>
    public static bool TryNormalizeOrigins(IEnumerable<string> origins, out List<string> normalized)
    {
        normalized = new List<string>();
        foreach (var origin in origins)
        {
            var value = NormalizeOrigin(origin);
            if (value is null)
                return false;
            if (!normalized.Contains(value))
                normalized.Add(value);
        }

        return true;
    }

    /// <summary>
    /// Returns the browser origin of one request, preferring Origin and falling back to Referer.
    /// </summary>
    public static string? NormalizeRequestOrigin(string? origin, string? referer)
    {
        var normalized = NormalizeOrigin(origin);
        if (normalized is not null)
            return normalized;

        if (string.IsNullOrWhiteSpace(referer) ||
            !Uri.TryCreate(referer.Trim(), UriKind.Absolute, out var refererUri))
            return null;
        if (refererUri.Scheme != Uri.UriSchemeHttp && refererUri.Scheme != Uri.UriSchemeHttps)
            return null;

        return NormalizeOrigin(refererUri.GetLeftPart(UriPartial.Authority));
    }
}
