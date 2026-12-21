namespace WorkspaceAPIs.Features.SkillRegistry;

/// <summary>
/// Decides which library skills switched off at the source stay readable by the caller.
/// </summary>
public static class LibrarySkillVisibility
{
    /// <summary>
    /// Whether a library skill is switched off platform-wide or marked disabled.
    /// </summary>
    public static bool IsSwitchedOff(Skill skill) =>
        skill.Type == ComponentTypeEnum.Platform && (!skill.IsActive || skill.IsDisabled);

    /// <summary>
    /// Whether the caller curates the library, so still reads skills hidden from end users.
    /// </summary>
    public static bool IsLibraryAdmin(IUserManagementGuardService guard) =>
        guard.HasRole(CustomRolesEnum.SA.ToString()) ||
        guard.HasRole(CustomRolesEnum.TA.ToString()) ||
        guard.HasRole(CustomRolesEnum.OM.ToString());

    /// <summary>
    /// Whether a library skill switched off at the source is hidden from this caller.
    /// </summary>
    public static bool IsHiddenFrom(Skill skill, IUserManagementGuardService guard) =>
        IsSwitchedOff(skill) && !IsLibraryAdmin(guard);
}
