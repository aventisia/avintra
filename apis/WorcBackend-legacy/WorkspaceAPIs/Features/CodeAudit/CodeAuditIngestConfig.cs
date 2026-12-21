namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Limits on how fast and how many code audit entries one workspace may store, counted in the Workspace database.
/// </summary>
public class CodeAuditIngestConfig
{
    /// <summary>
    /// Gets or sets how many entries one person may store per minute.
    /// </summary>
    public int MaxEntriesPerUserPerMinute { get; set; } = 20;

    /// <summary>
    /// Gets or sets how many entries one workspace may store per minute.
    /// </summary>
    public int MaxEntriesPerWorkspacePerMinute { get; set; } = 120;

    /// <summary>
    /// Gets or sets how many entries one workspace may hold at once.
    /// </summary>
    public int MaxEntriesPerWorkspace { get; set; } = 200_000;
}
