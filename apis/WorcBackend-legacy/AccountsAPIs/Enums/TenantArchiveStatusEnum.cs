namespace AccountsAPIs.Enums;

/// <summary>
/// Represents the archive lifecycle status of a tenant.
/// </summary>
public enum TenantArchiveStatusEnum
{
    /// <summary>
    /// The tenant is active and not scheduled for deletion.
    /// </summary>
    Active,

    /// <summary>
    /// The tenant was archived and is scheduled for permanent deletion after 30 days without a sign-in.
    /// </summary>
    Archived,

    /// <summary>
    /// The tenant was permanently purged and only its record remains.
    /// </summary>
    Deleted
}
