namespace WorkspaceAPIs.DTOs;

/// <summary>
/// Request body to enable or disable a library skill for the current tenant.
/// </summary>
public class SetSkillEnabledStateRequest
{
    /// <summary>
    /// Gets or sets a value indicating whether the library skill should be enabled; required.
    /// </summary>
    public bool? IsEnabled { get; set; }
}
