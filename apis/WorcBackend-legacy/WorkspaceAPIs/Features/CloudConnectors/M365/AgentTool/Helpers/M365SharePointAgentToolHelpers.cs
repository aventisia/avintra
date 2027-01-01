namespace WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;

/// <summary>
/// Turns a saved site address and model-supplied paths into Graph addresses that cannot leave that site.
/// </summary>
public static class M365SharePointAgentToolHelpers
{
    public const long MaxDownloadBytes = 10 * 1024 * 1024;
    public const int MaxUploadBytes = 4 * 1024 * 1024;

    private static readonly char[] ForbiddenNameCharacters = ['\\', '/', ':', '*', '?', '"', '<', '>', '|'];

    private static readonly HashSet<string> TextExtensions = new(StringComparer.OrdinalIgnoreCase)
    {
        ".txt", ".md", ".csv", ".json", ".xml", ".html", ".yaml", ".yml", ".log",
    };

    private static readonly HashSet<string> DocumentExtensions = new(StringComparer.OrdinalIgnoreCase)
    {
        ".pdf", ".docx", ".xlsx",
    };

    /// <summary>
    /// Removes the pre-signed links Graph puts on files, which would hand over content without the read action.
    /// </summary>
    public static JsonDocument WithoutDownloadLinks(JsonDocument result)
    {
        var root = JsonNode.Parse(result.RootElement.GetRawText());
        Strip(root);
        return JsonDocument.Parse(root?.ToJsonString() ?? "null");

        static void Strip(JsonNode? node)
        {
            if (node is JsonObject obj)
            {
                foreach (var key in obj.Select(property => property.Key).ToList())
                {
                    if (key.EndsWith(".downloadUrl", StringComparison.OrdinalIgnoreCase))
                    {
                        obj.Remove(key);
                    }
                    else
                    {
                        Strip(obj[key]);
                    }
                }
            }
            else if (node is JsonArray array)
            {
                foreach (var item in array)
                {
                    Strip(item);
                }
            }
        }
    }

    /// <summary>
    /// Builds the Graph address of a saved site URL.
    /// </summary>
    public static string SiteResource(string siteAddress)
    {
        if (!Uri.TryCreate(siteAddress, UriKind.Absolute, out var uri) ||
            uri.Scheme != Uri.UriSchemeHttps ||
            uri.Query.Length > 0 ||
            uri.Fragment.Length > 0 ||
            uri.UserInfo.Length > 0)
        {
            throw new M365AgentToolException($"'{siteAddress}' is not a site address.");
        }

        var path = uri.AbsolutePath.TrimEnd('/');
        return path.Length == 0 ? $"sites/{uri.Host}" : $"sites/{uri.Host}:{path}";
    }

    /// <summary>
    /// Escapes a path inside the site's Documents library. An empty result is the library root.
    /// </summary>
    public static string EscapeDrivePath(string path)
        => string.Join('/', path
            .Split('/', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            .Select(EscapeName));

    /// <summary>
    /// Escapes one file or folder name.
    /// </summary>
    public static string EscapeName(string name)
        => Uri.EscapeDataString(ValidateName(name));

    /// <summary>
    /// Returns the name when it is a single file or folder name.
    /// </summary>
    public static string ValidateName(string name)
        => name.Length > 0 &&
            name.Any(character => character != '.') &&
            name.IndexOfAny(ForbiddenNameCharacters) < 0 &&
            !name.Any(char.IsControl)
                ? name
                : throw new M365AgentToolException($"'{name}' is not a valid file or folder name. Give a path inside the site's Documents library.");

    /// <summary>
    /// Returns whether Download File can give the model this file's text.
    /// </summary>
    public static bool IsReadableFile(string fileName)
        => TextExtensions.Contains(Path.GetExtension(fileName)) || DocumentExtensions.Contains(Path.GetExtension(fileName));

    /// <summary>
    /// Returns whether Upload File can write this file.
    /// </summary>
    public static bool IsTextFile(string fileName)
        => TextExtensions.Contains(Path.GetExtension(fileName));
}
