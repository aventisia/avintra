namespace WorkspaceAPIs.Features.SkillRegistry;

/// <summary>
/// Packages and timeout the chat sandbox provides to runnable skill scripts.
/// </summary>
public class SkillScriptConfig
{
    /// <summary>
    /// Gets or sets the packages preinstalled in the chat sandbox.
    /// </summary>
    public string[] AllowedPackages { get; set; } = [];

    /// <summary>
    /// Gets or sets the longest timeout a skill script may state.
    /// </summary>
    public int MaxTimeoutSeconds { get; set; } = 120;
}
