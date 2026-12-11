namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Request body to enable or disable a global library skill platform-wide.
/// </summary>
public class SetSkillGlobalStateRequest
{
    /// <summary>
    /// Gets or sets a value indicating whether the global skill should be available; required.
    /// </summary>
    public bool? IsEnabled { get; set; }
}
