using System.IO.Compression;

namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Parses public GitHub skill URLs and extracts a skill folder from a zipball.
/// </summary>
public static class SkillRegistryHelpers
{
    public const int MaxSkillFiles = 100;
    public const long MaxSkillFileBytes = 1024 * 1024;
    public const long MaxSkillTotalBytes = 5 * 1024 * 1024;
    private const int MaxFilePathLength = 255;

    private static readonly char[] WindowsInvalidPathChars = { '\\', ':', '?', '*', '"', '<', '>', '|' };

    private static readonly HashSet<string> ReservedWindowsNames = new(
        new[] { "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$" }
            .Concat(Enumerable.Range(1, 9).Select(number => $"COM{number}"))
            .Concat(Enumerable.Range(1, 9).Select(number => $"LPT{number}")),
        StringComparer.OrdinalIgnoreCase);

    /// <summary>
    /// Location parsed from a public GitHub skill URL.
    /// </summary>
    /// <param name="Owner">Repository owner.</param>
    /// <param name="Repo">Repository name.</param>
    /// <param name="Branch">Branch when the URL names one.</param>
    /// <param name="SubPath">Subfolder or file path within the repo.</param>
    /// <param name="IsRaw">Whether the URL is a raw file URL.</param>
    /// <param name="IsSingleFile">Whether the URL addresses a single file.</param>
    public sealed record GitHubSkillLocation(
        string Owner,
        string Repo,
        string? Branch,
        string SubPath,
        bool IsRaw,
        bool IsSingleFile);

    /// <summary>
    /// Tries parsing a public GitHub repo, subfolder, or raw SKILL.md URL.
    /// </summary>
    /// <param name="url">The user-supplied URL.</param>
    /// <param name="location">The parsed location when parsing succeeds.</param>
    /// <param name="error">The user-facing error when parsing fails.</param>
    public static bool TryParseGitHubUrl(string? url, out GitHubSkillLocation? location, out string error)
    {
        location = null;
        error = "GitHub URL must be a public github.com repository or subfolder URL, or a raw.githubusercontent.com SKILL.md URL";

        if (string.IsNullOrWhiteSpace(url))
            return false;

        if (!Uri.TryCreate(url.Trim(), UriKind.Absolute, out var uri) || !uri.Scheme.Equals(Uri.UriSchemeHttps, StringComparison.OrdinalIgnoreCase))
            return false;

        var host = uri.Host.ToLowerInvariant();
        if (host == "raw.githubusercontent.com")
            return TryParseRawUrl(uri, out location, out error);

        if (host is "github.com" or "www.github.com")
            return TryParseGithubUrl(uri, out location, out error);

        return false;
    }

    private static bool TryParseRawUrl(Uri uri, out GitHubSkillLocation? location, out string error)
    {
        location = null;
        error = "Raw GitHub URL must look like https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}/SKILL.md";

        var segments = uri.AbsolutePath.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (segments.Length < 4)
            return false;

        var owner = segments[0].Trim();
        var repo = segments[1].Trim();
        var branch = segments[2].Trim();
        var path = string.Join('/', segments.Skip(3)).Trim('/').Trim();

        if (string.IsNullOrWhiteSpace(owner) || string.IsNullOrWhiteSpace(repo) || string.IsNullOrWhiteSpace(branch) || string.IsNullOrWhiteSpace(path))
            return false;

        if (owner.Any(c => !IsOwnerChar(c)) || repo.Any(c => !IsRepoChar(c)))
            return false;

        location = new GitHubSkillLocation(owner, StripGitSuffix(repo), branch, path, true, true);
        return true;
    }

    private static bool TryParseGithubUrl(Uri uri, out GitHubSkillLocation? location, out string error)
    {
        location = null;
        error = "GitHub URL must look like https://github.com/{owner}/{repo} or https://github.com/{owner}/{repo}/tree/{branch}/{subfolder}";

        var segments = uri.AbsolutePath.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (segments.Length < 2)
            return false;

        var owner = segments[0].Trim();
        var repo = StripGitSuffix(segments[1].Trim());
        if (string.IsNullOrWhiteSpace(owner) || string.IsNullOrWhiteSpace(repo))
            return false;

        if (owner.Any(c => !IsOwnerChar(c)) || repo.Any(c => !IsRepoChar(c)))
            return false;

        if (segments.Length == 2)
        {
            location = new GitHubSkillLocation(owner, repo, null, string.Empty, false, false);
            return true;
        }

        var kind = segments[2].ToLowerInvariant();
        if (kind is not ("tree" or "blob"))
            return false;

        if (segments.Length < 4)
            return false;

        var branch = segments[3].Trim();
        if (string.IsNullOrWhiteSpace(branch))
            return false;

        var subPath = segments.Length > 4 ? string.Join('/', segments.Skip(4)).Trim('/').Trim() : string.Empty;
        location = new GitHubSkillLocation(owner, repo, branch, subPath, false, kind == "blob");
        return true;
    }

    private static string StripGitSuffix(string repo)
    {
        return repo.EndsWith(".git", StringComparison.OrdinalIgnoreCase) ? repo[..^4] : repo;
    }

    private static bool IsOwnerChar(char c)
    {
        return char.IsLetterOrDigit(c) || c is '-' or '_';
    }

    private static bool IsRepoChar(char c)
    {
        return char.IsLetterOrDigit(c) || c is '-' or '_' or '.';
    }

    /// <summary>
    /// Builds a codeload zipball URL for a repo and branch.
    /// </summary>
    /// <param name="location">The parsed GitHub location.</param>
    /// <param name="branch">The branch to download.</param>
    public static string BuildZipballUrl(GitHubSkillLocation location, string branch)
    {
        return $"https://codeload.github.com/{location.Owner}/{location.Repo}/zip/refs/heads/{Uri.EscapeDataString(branch)}";
    }

    /// <summary>
    /// Builds a raw file URL for a single github.com blob path.
    /// </summary>
    /// <param name="location">The parsed GitHub location.</param>
    /// <param name="branch">The branch to download.</param>
    public static string BuildRawUrl(GitHubSkillLocation location, string branch)
    {
        return $"https://raw.githubusercontent.com/{location.Owner}/{location.Repo}/{Uri.EscapeDataString(branch)}/{location.SubPath.TrimStart('/')}";
    }

    /// <summary>
    /// Why a skill archive could not be extracted.
    /// </summary>
    public enum SkillArchiveFailure
    {
        None,
        NotFound,
        TooLarge,
        TooManyFiles,
        UnsafePath,
        DuplicatePath,
        Unreadable,
    }

    /// <summary>
    /// Result of extracting a skill folder from a zipball.
    /// </summary>
    /// <param name="Failure">What went wrong, or <c>None</c>.</param>
    /// <param name="Files">Relative file path to UTF-8 content, including SKILL.md.</param>
    public sealed record SkillArchiveResult(
        SkillArchiveFailure Failure,
        Dictionary<string, string> Files)
    {
        public static SkillArchiveResult NotFound()
        {
            return new(SkillArchiveFailure.NotFound, new(StringComparer.OrdinalIgnoreCase));
        }

        public static SkillArchiveResult TooLarge()
        {
            return new(SkillArchiveFailure.TooLarge, new(StringComparer.OrdinalIgnoreCase));
        }

        public static SkillArchiveResult TooManyFiles()
        {
            return new(SkillArchiveFailure.TooManyFiles, new(StringComparer.OrdinalIgnoreCase));
        }

        public static SkillArchiveResult UnsafePath()
        {
            return new(SkillArchiveFailure.UnsafePath, new(StringComparer.OrdinalIgnoreCase));
        }

        public static SkillArchiveResult DuplicatePath()
        {
            return new(SkillArchiveFailure.DuplicatePath, new(StringComparer.OrdinalIgnoreCase));
        }

        public static SkillArchiveResult Unreadable()
        {
            return new(SkillArchiveFailure.Unreadable, new(StringComparer.OrdinalIgnoreCase));
        }
    }

    /// <summary>
    /// Whether a path can be stored as a skill file: relative, forward-slash separated,
    /// with no empty, current, or parent segments, no characters Windows forbids in a name,
    /// no reserved Windows device names, and at most 255 characters.
    /// </summary>
    /// <param name="path">The relative path to check.</param>
    public static bool IsSafeRelativeFilePath(string? path)
    {
        if (string.IsNullOrWhiteSpace(path) || path.Length > MaxFilePathLength)
            return false;

        if (path[0] == '/' || path[^1] == '/' || path.Any(char.IsControl)
            || path.IndexOfAny(WindowsInvalidPathChars) >= 0)
            return false;

        return path.Split('/').All(IsSafePathSegment);
    }

    private static bool IsSafePathSegment(string segment)
    {
        if (segment.Length == 0 || segment is "." or ".." || segment[^1] is '.' or ' ')
            return false;

        return !ReservedWindowsNames.Contains(segment.Split('.')[0].TrimEnd(' '));
    }

    /// <summary>
    /// Whether the path is the root SKILL.md file, matched case-insensitively.
    /// </summary>
    /// <param name="path">The relative skill file path.</param>
    public static bool IsRootSkillMarkdown(string? path)
    {
        return string.Equals(path, "SKILL.md", StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>
    /// Returns the UTF-8 byte size of skill file text.
    /// </summary>
    /// <param name="content">The file text.</param>
    public static long GetUtf8ByteCount(string? content)
    {
        return System.Text.Encoding.UTF8.GetByteCount(content ?? string.Empty);
    }

    /// <summary>
    /// Rewrites matching skill names inside a React Flow graph's <c>__SkillsConfig__</c> inputs.
    /// </summary>
    /// <param name="reactFlowObject">The serialized flow graph.</param>
    /// <param name="oldName">The former skill name.</param>
    /// <param name="newName">The new skill name.</param>
    /// <param name="updated">The rewritten graph when changed.</param>
    public static bool TryRewriteSkillReferencesInReactFlow(
        string? reactFlowObject,
        string oldName,
        string newName,
        out string updated)
    {
        updated = reactFlowObject ?? string.Empty;
        if (string.IsNullOrWhiteSpace(reactFlowObject))
            return false;

        JsonNode? root;
        try
        {
            root = JsonNode.Parse(reactFlowObject);
        }
        catch (System.Text.Json.JsonException)
        {
            return false;
        }

        if (root is not JsonObject rootObject || rootObject["nodes"] is not JsonArray nodes)
            return false;

        var changed = false;
        foreach (var node in nodes)
        {
            if (node is not JsonObject nodeObject ||
                nodeObject["data"] is not JsonObject data ||
                data["inputs"] is not JsonArray inputs)
            {
                continue;
            }

            foreach (var input in inputs)
            {
                if (input is not JsonObject inputObject ||
                    inputObject["key"] is not JsonValue keyValue ||
                    !keyValue.TryGetValue<string>(out var key) ||
                    string.IsNullOrWhiteSpace(key) ||
                    !key.Contains("__SkillsConfig__", StringComparison.OrdinalIgnoreCase) ||
                    inputObject["value"] is null)
                {
                    continue;
                }

                var valueNode = inputObject["value"];
                if (valueNode is JsonObject valueObject)
                {
                    changed |= RewriteSkillsArray(valueObject, oldName, newName);
                }
                else if (valueNode is JsonValue value &&
                         value.TryGetValue<string>(out var innerJson) &&
                         !string.IsNullOrWhiteSpace(innerJson))
                {
                    try
                    {
                        if (JsonNode.Parse(innerJson) is JsonObject innerObject &&
                            RewriteSkillsArray(innerObject, oldName, newName))
                        {
                            inputObject["value"] = innerObject.ToJsonString();
                            changed = true;
                        }
                    }
                    catch (System.Text.Json.JsonException)
                    {
                        // Leave unreadable embedded configs untouched.
                    }
                }
            }
        }

        if (!changed)
            return false;

        updated = rootObject.ToJsonString();
        return true;
    }

    /// <summary>
    /// Rewrites matching skill names inside a published flow version's resource references snapshot.
    /// </summary>
    /// <param name="resourceReferences">The serialized reference dictionary.</param>
    /// <param name="oldName">The former skill name.</param>
    /// <param name="newName">The new skill name.</param>
    /// <param name="updated">The rewritten references when changed.</param>
    public static bool TryRewriteSkillReferencesInResourceReferences(
        string? resourceReferences,
        string oldName,
        string newName,
        out string updated)
    {
        updated = resourceReferences ?? string.Empty;
        if (string.IsNullOrWhiteSpace(resourceReferences))
            return false;

        JsonNode? root;
        try
        {
            root = JsonNode.Parse(resourceReferences);
        }
        catch (System.Text.Json.JsonException)
        {
            return false;
        }

        if (root is not JsonObject rootObject || !RewriteSkillsArray(rootObject, oldName, newName))
            return false;

        updated = rootObject.ToJsonString();
        return true;
    }

    private static bool RewriteSkillsArray(JsonObject configObject, string oldName, string newName)
    {
        if (configObject["skills"] is not JsonArray skillsArray)
            return false;

        var changed = false;
        for (var index = 0; index < skillsArray.Count; index++)
        {
            if (skillsArray[index] is JsonValue value &&
                value.TryGetValue<string>(out var skillName) &&
                string.Equals(skillName, oldName, StringComparison.OrdinalIgnoreCase))
            {
                skillsArray[index] = JsonValue.Create(newName);
                changed = true;
            }
        }
        return changed;
    }

    /// <summary>
    /// Extracts SKILL.md and every file under its directory from a zipball archive,
    /// keeping each file's path relative to that directory.
    /// </summary>
    /// <param name="zipBytes">The downloaded zipball bytes.</param>
    /// <param name="subPath">The requested subfolder within the repo.</param>
    /// <param name="cancellationToken">Cancels the extraction.</param>
    public static async Task<SkillArchiveResult> TryExtractSkillDirectoryAsync(
        byte[] zipBytes,
        string subPath,
        CancellationToken cancellationToken)
    {
        const long MaxEntryBytes = 1024 * 1024;
        const long MaxTotalBytes = 5 * 1024 * 1024;
        const int MaxEntries = 5000;

        var wantedDir = NormalizeDir(subPath);

        List<(string Dir, string FileName)> entries;
        try
        {
            entries = ListArchiveEntries(zipBytes, MaxEntries, cancellationToken);
        }
        catch (OperationCanceledException)
        {
            throw;
        }
        catch
        {
            return SkillArchiveResult.Unreadable();
        }

        string skillDir;
        if (!string.IsNullOrEmpty(wantedDir))
        {
            skillDir = wantedDir;
            if (!entries.Any(e => e.Dir == skillDir && e.FileName.Equals("SKILL.md", StringComparison.Ordinal)))
                return SkillArchiveResult.NotFound();
        }
        else
        {
            var rootSkill = entries.Any(e => e.Dir == string.Empty && e.FileName.Equals("SKILL.md", StringComparison.Ordinal));
            if (rootSkill)
            {
                skillDir = string.Empty;
            }
            else
            {
                var firstSkillDir = entries
                    .Where(e => e.FileName.Equals("SKILL.md", StringComparison.Ordinal))
                    .Select(e => e.Dir)
                    .OrderBy(d => d.Length)
                    .FirstOrDefault();
                if (firstSkillDir is null)
                    return SkillArchiveResult.NotFound();
                skillDir = firstSkillDir;
            }
        }

        var files = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var totalBytes = 0L;
        try
        {
            using var outer = new MemoryStream(zipBytes, writable: false);
            using var archive = new ZipArchive(outer, ZipArchiveMode.Read);
            var scanned = 0;
            foreach (var entry in archive.Entries)
            {
                cancellationToken.ThrowIfCancellationRequested();
                if (++scanned > MaxEntries)
                    return SkillArchiveResult.TooLarge();
                if (string.IsNullOrEmpty(entry.Name))
                    continue;

                var relative = StripTopLevel(entry.FullName);
                if (string.IsNullOrWhiteSpace(relative))
                    continue;

                var dir = GetDirectory(relative);
                var fileName = Path.GetFileName(relative);
                if (string.IsNullOrWhiteSpace(fileName) || fileName != relative.Split('/').Last())
                    continue;

                if (fileName.Equals(".gitattributes", StringComparison.OrdinalIgnoreCase))
                    continue;

                var isInSkillDirectory = dir == skillDir
                    || (skillDir.Length == 0 ? dir.Length > 0 : IsUnderDirectory(dir, skillDir));
                if (!isInSkillDirectory)
                    continue;

                var filePath = skillDir.Length == 0 ? relative : relative[(skillDir.Length + 1)..];
                if (!IsSafeRelativeFilePath(filePath))
                    return SkillArchiveResult.UnsafePath();

                if (files.ContainsKey(filePath))
                {
                    if (files.Keys.Contains(filePath, StringComparer.Ordinal))
                        continue;
                    return SkillArchiveResult.DuplicatePath();
                }

                if (files.Count >= MaxSkillFiles)
                    return SkillArchiveResult.TooManyFiles();

                var content = await ReadEntryTextAsync(entry, MaxEntryBytes, cancellationToken);
                if (content is null)
                    return SkillArchiveResult.TooLarge();

                totalBytes += System.Text.Encoding.UTF8.GetByteCount(content);
                if (totalBytes > MaxTotalBytes)
                    return SkillArchiveResult.TooLarge();

                files.Add(filePath, content);
            }
        }
        catch (OperationCanceledException)
        {
            throw;
        }
        catch
        {
            return SkillArchiveResult.Unreadable();
        }

        if (!files.ContainsKey("SKILL.md"))
            return SkillArchiveResult.NotFound();

        return new(SkillArchiveFailure.None, files);
    }

    private static List<(string Dir, string FileName)> ListArchiveEntries(
        byte[] zipBytes,
        int maxEntries,
        CancellationToken cancellationToken)
    {
        var entries = new List<(string Dir, string FileName)>();
        using var outer = new MemoryStream(zipBytes, writable: false);
        using var archive = new ZipArchive(outer, ZipArchiveMode.Read);
        foreach (var entry in archive.Entries)
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (entries.Count >= maxEntries)
                break;
            if (string.IsNullOrEmpty(entry.Name))
                continue;

            var relative = StripTopLevel(entry.FullName);
            if (string.IsNullOrWhiteSpace(relative))
                continue;

            var fileName = Path.GetFileName(relative);
            if (string.IsNullOrWhiteSpace(fileName) || fileName != relative.Split('/').Last())
                continue;

            entries.Add((GetDirectory(relative), fileName));
        }
        return entries;
    }

    private static async Task<string?> ReadEntryTextAsync(
        ZipArchiveEntry entry,
        long maxBytes,
        CancellationToken cancellationToken)
    {
        using var dataStream = entry.Open();
        using var entryStream = new MemoryStream();
        var buffer = new byte[81920];
        long total = 0;
        int read;
        while ((read = await dataStream.ReadAsync(buffer, cancellationToken)) > 0)
        {
            total += read;
            if (total > maxBytes)
                return null;
            entryStream.Write(buffer, 0, read);
        }
        if (total == 0)
            return string.Empty;
        return System.Text.Encoding.UTF8.GetString(entryStream.ToArray()).Replace("\0", string.Empty);
    }

    private static bool IsUnderDirectory(string dir, string parentDir)
    {
        return !string.IsNullOrEmpty(parentDir) && dir.StartsWith(parentDir + '/', StringComparison.Ordinal);
    }

    private static string StripTopLevel(string entryName)
    {
        var cleaned = entryName.Replace('\\', '/').Trim().Trim('/');
        var slash = cleaned.IndexOf('/');
        return slash < 0 ? string.Empty : cleaned[(slash + 1)..].Trim('/');
    }

    private static string GetDirectory(string relative)
    {
        var slash = relative.LastIndexOf('/');
        return slash < 0 ? string.Empty : relative[..slash].Trim('/');
    }

    private static string NormalizeDir(string subPath)
    {
        var cleaned = (subPath ?? string.Empty).Replace('\\', '/').Trim().Trim('/');
        if (cleaned.EndsWith("SKILL.md", StringComparison.OrdinalIgnoreCase))
        {
            var slash = cleaned.LastIndexOf('/');
            return slash < 0 ? string.Empty : cleaned[..slash];
        }
        return cleaned;
    }
}
