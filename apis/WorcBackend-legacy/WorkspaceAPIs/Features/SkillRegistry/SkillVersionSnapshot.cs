namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Captured skill name, description and files stored in a skill version snapshot.
/// </summary>
public sealed class SkillVersionSnapshot
{
    public string Name { get; set; } = string.Empty;

    public string? Description { get; set; }

    public List<SkillVersionFileSnapshot> Files { get; set; } = new();
}

/// <summary>
/// Captured file entry stored in a skill version snapshot.
/// </summary>
public sealed class SkillVersionFileSnapshot
{
    public string FileName { get; set; } = string.Empty;

    public string Content { get; set; } = string.Empty;

    public string? FileType { get; set; }

    public bool IsRunnable { get; set; }

    public string? RunnablePackages { get; set; }

    public int? RunnableTimeoutSeconds { get; set; }
}

/// <summary>
/// Serializes and deserializes skill version snapshots stored as JSON.
/// </summary>
public static class SkillVersionSnapshotHelpers
{
    private static readonly JsonSerializerOptions SnapshotJsonOptions = new(JsonSerializerDefaults.Web);

    /// <summary>
    /// Serializes a snapshot to its stored JSON form.
    /// </summary>
    /// <param name="snapshot">The snapshot to serialize.</param>
    public static string Serialize(SkillVersionSnapshot snapshot)
    {
        return System.Text.Json.JsonSerializer.Serialize(snapshot, SnapshotJsonOptions);
    }

    /// <summary>
    /// Builds a snapshot from a skill and its files.
    /// </summary>
    /// <param name="skill">The skill metadata source.</param>
    /// <param name="files">The skill files to capture.</param>
    public static SkillVersionSnapshot Create(Skill skill, IEnumerable<SkillFile> files)
    {
        var orderedFiles = files
            .OrderBy(file => SkillRegistryHelpers.IsRootSkillMarkdown(file.FileName) ? 0 : 1)
            .ThenBy(file => file.FileName, StringComparer.OrdinalIgnoreCase)
            .ToList();

        return new SkillVersionSnapshot
        {
            Name = skill.Name,
            Description = skill.Description,
            Files = orderedFiles.Select(file => new SkillVersionFileSnapshot
            {
                FileName = file.FileName,
                Content = file.Content,
                FileType = file.FileType,
                IsRunnable = file.IsRunnable,
                RunnablePackages = file.RunnablePackages,
                RunnableTimeoutSeconds = file.RunnableTimeoutSeconds,
            }).ToList(),
        };
    }

    /// <summary>
    /// Deserializes a stored snapshot, returning null when the JSON is unreadable.
    /// </summary>
    /// <param name="json">The stored snapshot JSON.</param>
    public static SkillVersionSnapshot? TryDeserialize(string? json)
    {
        if (string.IsNullOrWhiteSpace(json))
            return null;

        try
        {
            return System.Text.Json.JsonSerializer.Deserialize<SkillVersionSnapshot>(json, SnapshotJsonOptions);
        }
        catch (System.Text.Json.JsonException)
        {
            return null;
        }
    }
}
