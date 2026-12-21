namespace WorkspaceAPIs.Entities;

/// <summary>
/// Holds a workspace's code audit retention setting. There is one row per tenant.
/// </summary>
[Table("audit_CodeAuditSettings")]
public class CodeAuditSettings : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the unique identifier for the tenant, enabling multi-tenancy support.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets how many days code audit entries are kept.
    /// </summary>
    public int RetentionDays { get; set; } = 90;
}
