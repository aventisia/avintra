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
        return Cut(text, maxChars);
    }

    public static string? NormalizeText(string? text, int maxChars)
    {
        if (string.IsNullOrWhiteSpace(text))
            return null;

        text = Storable(text);
        return text.Length > maxChars ? Cut(text, maxChars) : text;
    }

    // IMPORTANT NOTE: PostgreSQL rejects NUL, and half a surrogate pair cannot be written; either would lose the entry.
    private static string Storable(string text) => text.Replace("\0", "\\0");

    private static string Cut(string text, int maxChars) =>
        text[..(char.IsHighSurrogate(text[maxChars - 1]) ? maxChars - 1 : maxChars)];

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

    /// <summary>
    /// The stored form of one reported run; the caller sets who it belongs to and the normalized outcome.
    /// </summary>
    public static CodeAuditEntry ToEntry(InsertCodeAuditEntryDto dto, string outcome)
    {
        var codeTruncated = dto.CodeTruncated;
        var code = Truncate(Storable(dto.Code ?? string.Empty), MaxCodeChars, ref codeTruncated);

        return new CodeAuditEntry
        {
            Id = Guid.NewGuid(),
            SandboxId = NormalizeText(dto.SandboxId, MaxSandboxIdChars),
            Timestamp = DateTimeOffset.UtcNow,
            CodeSha256 = ResolveCodeSha256(code),
            Code = code,
            CodeTruncated = codeTruncated,
            Outcome = outcome,
            ExitCode = dto.ExitCode,
            TimedOut = dto.TimedOut,
            OomKilled = dto.OomKilled,
            OutputLimitHit = dto.OutputLimitHit,
            DurationMs = dto.DurationMs is >= 0 ? dto.DurationMs : null,
            WorkspaceReset = dto.WorkspaceReset,
            Error = NormalizeText(dto.Error, MaxErrorChars),
            Files = NormalizeFiles(dto.Files),
        };
    }

    public static List<string> ReadInputNames(string inputsJson)
    {
        using var inputs = System.Text.Json.JsonDocument.Parse(inputsJson);
        return inputs.RootElement.EnumerateObject()
            .Select(input => NormalizeText(input.Name, MaxFileNameChars) ?? input.Name)
            .ToList();
    }

    public static string ResolveCodeSha256(string code) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(code))).ToLowerInvariant();
}
