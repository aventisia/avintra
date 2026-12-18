namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Parsed <c>name</c> and <c>description</c> front-matter values from a SKILL.md file.
/// </summary>
/// <param name="HasFrontMatter">Whether the file opens with a closed YAML front-matter block.</param>
/// <param name="HasName">Whether a non-empty <c>name</c> key was present.</param>
/// <param name="Name">The parsed name when present.</param>
/// <param name="HasDescription">Whether a non-empty <c>description</c> key was present.</param>
/// <param name="Description">The parsed description when present.</param>
public sealed record SkillFrontMatter(
    bool HasFrontMatter,
    bool HasName,
    string? Name,
    bool HasDescription,
    string? Description);

/// <summary>
/// Parser for SKILL.md YAML front-matter used by skill import and metadata sync.
/// Only the required <c>name</c> and <c>description</c> keys are extracted.
/// </summary>
public static class SkillMarkdownParser
{
    private static readonly SkillFrontMatter EmptyMetadata = new(false, false, null, false, null);

    /// <summary>
    /// Extracts <c>name</c> and <c>description</c> from the YAML front-matter of a SKILL.md file.
    /// </summary>
    /// <param name="content">The full text of the SKILL.md file.</param>
    /// <param name="fallbackName">Name to use when the front-matter does not declare one.</param>
    /// <returns>
    /// A tuple containing the skill name and description. Returns <c>null</c> when
    /// the file has no valid YAML front-matter.
    /// </returns>
    public static (string Name, string Description)? Parse(string content, string fallbackName)
    {
        var metadata = ParseFrontMatter(content);
        if (!metadata.HasFrontMatter)
            return null;

        return (
            metadata.HasName ? metadata.Name! : fallbackName,
            metadata.Description ?? string.Empty);
    }

    /// <summary>
    /// Checks whether SKILL.md front-matter declares a <c>name</c> or <c>description</c> key.
    /// </summary>
    /// <param name="content">The full text of the SKILL.md file.</param>
    public static bool HasNameOrDescription(string content)
    {
        var metadata = ParseFrontMatter(content);
        return metadata.HasFrontMatter && (metadata.HasName || metadata.HasDescription);
    }

    /// <summary>
    /// Parses top-level scalar <c>name</c> and <c>description</c> values from SKILL.md YAML front-matter.
    /// </summary>
    /// <param name="content">The full text of the SKILL.md file.</param>
    public static SkillFrontMatter ParseFrontMatter(string? content)
    {
        if (string.IsNullOrWhiteSpace(content))
            return EmptyMetadata;

        var normalized = content.Replace("\r\n", "\n").Replace('\r', '\n');
        if (normalized.Length > 0 && normalized[0] == '\uFEFF')
            normalized = normalized[1..];

        var lines = normalized.Split('\n');
        var startIndex = 0;
        while (startIndex < lines.Length && string.IsNullOrWhiteSpace(lines[startIndex]))
            startIndex++;

        if (startIndex >= lines.Length || !lines[startIndex].Trim().Equals("---", StringComparison.Ordinal))
            return EmptyMetadata;

        var endIndex = -1;
        for (var index = startIndex + 1; index < lines.Length; index++)
        {
            if (lines[index].Trim().Equals("---", StringComparison.Ordinal))
            {
                endIndex = index;
                break;
            }
        }

        if (endIndex < 0)
            return EmptyMetadata;

        var values = new Dictionary<string, string?>(StringComparer.OrdinalIgnoreCase);
        var lineIndex = startIndex + 1;
        while (lineIndex < endIndex)
        {
            var rawLine = lines[lineIndex];
            if (string.IsNullOrWhiteSpace(rawLine) || rawLine.TrimStart().StartsWith('#'))
            {
                lineIndex++;
                continue;
            }

            if (rawLine[0] is ' ' or '\t' || rawLine.TrimStart().StartsWith('-'))
            {
                lineIndex++;
                continue;
            }

            var colonIndex = rawLine.IndexOf(':');
            if (colonIndex <= 0)
            {
                lineIndex++;
                continue;
            }

            var key = rawLine[..colonIndex].Trim();
            var rawValue = rawLine[(colonIndex + 1)..].Trim();
            lineIndex++;

            var isWantedKey = key.Equals("name", StringComparison.OrdinalIgnoreCase) ||
                              key.Equals("description", StringComparison.OrdinalIgnoreCase);
            if (!isWantedKey)
            {
                while (lineIndex < endIndex && IsIndentedContinuation(lines[lineIndex]))
                    lineIndex++;
                continue;
            }

            string? value;
            if (IsBlockScalarHeader(rawValue))
            {
                (value, lineIndex) = ReadBlockScalar(lines, lineIndex, endIndex, rawValue);
            }
            else
            {
                value = ReadScalarValue(rawValue);
                if (!IsQuotedScalar(rawValue))
                {
                    var continuation = new List<string>();
                    while (lineIndex < endIndex)
                    {
                        var next = lines[lineIndex];
                        if (string.IsNullOrWhiteSpace(next))
                        {
                            continuation.Add(string.Empty);
                            lineIndex++;
                            continue;
                        }

                        if (next[0] is not (' ' or '\t'))
                            break;

                        continuation.Add(next.Trim());
                        lineIndex++;
                    }

                    while (continuation.Count > 0 && continuation[^1].Length == 0)
                        continuation.RemoveAt(continuation.Count - 1);

                    if (continuation.Count > 0)
                    {
                        var joinedContinuation = string.Join(" ", continuation.Where(part => part.Length > 0));
                        value = string.IsNullOrEmpty(value)
                            ? joinedContinuation
                            : $"{value} {joinedContinuation}";
                    }
                }
            }

            var trimmedValue = value?.Trim();
            values[key] = string.IsNullOrWhiteSpace(trimmedValue) ? null : trimmedValue;
        }

        var hasName = values.TryGetValue("name", out var name) && !string.IsNullOrWhiteSpace(name);
        var hasDescription = values.TryGetValue("description", out var description) && !string.IsNullOrWhiteSpace(description);

        return new SkillFrontMatter(
            true,
            hasName,
            hasName ? name : null,
            hasDescription,
            hasDescription ? description : null);
    }

    private static bool IsIndentedContinuation(string line)
    {
        return string.IsNullOrWhiteSpace(line) || line[0] is ' ' or '\t';
    }

    private static bool IsBlockScalarHeader(string rawValue)
    {
        return rawValue.Length > 0 && rawValue[0] is '|' or '>';
    }

    private static bool IsQuotedScalar(string rawValue)
    {
        return rawValue.Length > 0 && rawValue[0] is '"' or '\'';
    }

    private static (string Value, int NextIndex) ReadBlockScalar(
        string[] lines,
        int startIndex,
        int endIndex,
        string header)
    {
        var literal = header[0] == '|';
        var chomp = header.Contains('-') ? "strip" : header.Contains('+') ? "keep" : "clip";
        var explicitIndent = 0;
        foreach (var ch in header[1..])
        {
            if (char.IsDigit(ch))
            {
                explicitIndent = explicitIndent * 10 + (ch - '0');
            }
        }

        var collected = new List<string>();
        var blockIndent = -1;
        var index = startIndex;
        while (index < endIndex)
        {
            var line = lines[index];
            if (string.IsNullOrWhiteSpace(line))
            {
                collected.Add(string.Empty);
                index++;
                continue;
            }

            var indent = CountLeadingSpaces(line);
            if (indent == 0)
                break;

            if (blockIndent < 0)
                blockIndent = explicitIndent > 0 ? Math.Min(explicitIndent, indent) : indent;
            if (indent < blockIndent)
                break;

            collected.Add(line.Length >= blockIndent ? line[blockIndent..] : string.Empty);
            index++;
        }

        var trailingBlankCount = 0;
        while (collected.Count > 0 && collected[^1].Length == 0)
        {
            collected.RemoveAt(collected.Count - 1);
            trailingBlankCount++;
        }

        var value = literal ? string.Join("\n", collected) : FoldLines(collected);
        if (chomp == "keep")
        {
            value += "\n" + new string('\n', trailingBlankCount);
        }
        else if (chomp == "clip")
        {
            value += "\n";
        }

        return (value, index);
    }

    private static int CountLeadingSpaces(string line)
    {
        var count = 0;
        while (count < line.Length && line[count] == ' ')
            count++;
        return count;
    }

    private static string FoldLines(IReadOnlyList<string> lines)
    {
        var builder = new System.Text.StringBuilder();
        foreach (var line in lines)
        {
            if (line.Length == 0)
            {
                builder.Append('\n');
                continue;
            }

            if (builder.Length > 0 && builder[^1] != '\n')
                builder.Append(' ');
            builder.Append(line);
        }
        return builder.ToString();
    }

    private static string ReadScalarValue(string rawValue)
    {
        if (rawValue.Length == 0)
            return string.Empty;

        if (rawValue[0] == '"')
            return ReadDoubleQuotedScalar(rawValue);

        if (rawValue[0] == '\'')
            return ReadSingleQuotedScalar(rawValue);

        var commentIndex = rawValue.IndexOf(" #", StringComparison.Ordinal);
        return (commentIndex >= 0 ? rawValue[..commentIndex] : rawValue).Trim();
    }

    private static string ReadDoubleQuotedScalar(string rawValue)
    {
        var builder = new System.Text.StringBuilder();
        for (var index = 1; index < rawValue.Length; index++)
        {
            var ch = rawValue[index];
            if (ch == '"')
                break;

            if (ch != '\\' || index + 1 >= rawValue.Length)
            {
                builder.Append(ch);
                continue;
            }

            var escaped = rawValue[++index];
            switch (escaped)
            {
                case 'n':
                    builder.Append('\n');
                    break;
                case 'r':
                    builder.Append('\r');
                    break;
                case 't':
                    builder.Append('\t');
                    break;
                case '"':
                    builder.Append('"');
                    break;
                case '\\':
                    builder.Append('\\');
                    break;
                case '/':
                    builder.Append('/');
                    break;
                case 'u' when index + 4 < rawValue.Length &&
                              int.TryParse(rawValue.AsSpan(index + 1, 4), System.Globalization.NumberStyles.HexNumber, null, out var codePoint):
                    builder.Append((char)codePoint);
                    index += 4;
                    break;
                default:
                    builder.Append(escaped);
                    break;
            }
        }
        return builder.ToString().Trim();
    }

    private static string ReadSingleQuotedScalar(string rawValue)
    {
        var builder = new System.Text.StringBuilder();
        for (var index = 1; index < rawValue.Length; index++)
        {
            var ch = rawValue[index];
            if (ch == '\'')
            {
                if (index + 1 < rawValue.Length && rawValue[index + 1] == '\'')
                {
                    builder.Append('\'');
                    index++;
                    continue;
                }
                break;
            }
            builder.Append(ch);
        }
        return builder.ToString().Trim();
    }
}
