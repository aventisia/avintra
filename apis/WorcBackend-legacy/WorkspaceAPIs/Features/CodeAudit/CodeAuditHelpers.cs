namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Shared limits and validation for code audit entries; the sandbox redacts secrets before an entry is sent.
/// </summary>
public static class CodeAuditHelpers
{
    public const int DefaultRetentionDays = 90;
    public const int MinRetentionDays = 1;
    public const int MaxRetentionDays = 3650;
    public const int MaxCodeChars = 20_000;
    public const int MaxErrorChars = 500;
    public const int MaxSandboxIdChars = 64;
    public const int MaxFiles = 200;
    public const int MaxFileNameChars = 500;

    private static readonly HashSet<string> AllowedOutcomes = new(StringComparer.Ordinal)
    {
        "success",
        "error",
        "timeout",
        "oom",
        "output_limit",
    };

    public static bool IsAllowedOutcome(string? outcome) =>
        !string.IsNullOrWhiteSpace(outcome) && AllowedOutcomes.Contains(outcome.Trim().ToLowerInvariant());

    public static string NormalizeOutcome(string? outcome) =>
        string.IsNullOrWhiteSpace(outcome) ? "error" : outcome.Trim().ToLowerInvariant();

    public static string Truncate(string text, int maxChars, ref bool truncated)
    {
        if (text.Length <= maxChars)
            return text;

        truncated = true;
        return text[..maxChars];
    }

    public static string? NormalizeText(string? text, int maxChars)
    {
        if (string.IsNullOrWhiteSpace(text))
            return null;

        return text.Length > maxChars ? text[..maxChars] : text;
    }

    public static List<string> NormalizeFiles(IEnumerable<string>? files)
    {
        if (files is null)
            return new List<string>();

        var normalized = new List<string>();
        foreach (var file in files)
        {
            if (string.IsNullOrWhiteSpace(file))
                continue;

            normalized.Add(NormalizeText(file.Trim(), MaxFileNameChars)!);
            if (normalized.Count == MaxFiles)
                break;
        }

        return normalized;
    }

    public static string ResolveCodeSha256(string code) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(code))).ToLowerInvariant();
}
