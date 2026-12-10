using System.IO.Compression;

namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Parses public GitHub skill URLs and extracts SKILL.md sibling files from a zipball.
/// </summary>
public static class SkillRegistryHelpers
{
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
        Unreadable,
    }

    /// <summary>
    /// Result of extracting a skill directory from a zipball.
    /// </summary>
    /// <param name="Failure">What went wrong, or <c>None</c>.</param>
    /// <param name="Files">File name to UTF-8 content for SKILL.md plus siblings.</param>
    /// <param name="SkippedNested">Files below SKILL.md's directory that were not imported.</param>
    public sealed record SkillArchiveResult(
        SkillArchiveFailure Failure,
        Dictionary<string, string> Files,
        int SkippedNested)
    {
        public static SkillArchiveResult NotFound()
        {
            return new(SkillArchiveFailure.NotFound, new(StringComparer.OrdinalIgnoreCase), 0);
        }

        public static SkillArchiveResult TooLarge()
        {
            return new(SkillArchiveFailure.TooLarge, new(StringComparer.OrdinalIgnoreCase), 0);
        }

        public static SkillArchiveResult Unreadable()
        {
            return new(SkillArchiveFailure.Unreadable, new(StringComparer.OrdinalIgnoreCase), 0);
        }
    }

    /// <summary>
    /// Extracts SKILL.md and its same-directory sibling files from a zipball archive.
    /// Only direct files sharing SKILL.md's directory are returned; nested paths are counted as skipped.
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
        var skippedNested = 0;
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

                if (dir != skillDir)
                {
                    if (IsUnderDirectory(dir, skillDir))
                        skippedNested++;
                    continue;
                }

                if (files.Count >= 50)
                    continue;

                var content = await ReadEntryTextAsync(entry, MaxEntryBytes, cancellationToken);
                if (content is null)
                    return SkillArchiveResult.TooLarge();

                totalBytes += System.Text.Encoding.UTF8.GetByteCount(content);
                if (totalBytes > MaxTotalBytes)
                    return SkillArchiveResult.TooLarge();

                files.TryAdd(fileName, content);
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

        return new(SkillArchiveFailure.None, files, skippedNested);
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
