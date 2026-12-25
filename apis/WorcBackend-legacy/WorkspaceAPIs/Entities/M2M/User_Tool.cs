namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents a connector a user has added to their Home chat catalog.
/// </summary>
[Table("ai_UserTools")]
public class User_Tool : IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the record identifier.
    /// </summary>
    [Key]
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets the tenant ID, used for filtering in multi-tenant scenarios.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the ID of the user who owns this connector.
    /// </summary>
    public Guid UserId { get; set; }

    /// <summary>
    /// Navigation property that links to the owning user.
    /// </summary>
    [ForeignKey("UserId")]
    public virtual WorkspaceUser? User { get; set; }

    /// <summary>
    /// Gets or sets the ID of the library tool, when the connector is a library tool.
    /// </summary>
    public Guid? PlatformToolId { get; set; }

    /// <summary>
    /// Navigation property that links to the library tool.
    /// </summary>
    [ForeignKey("PlatformToolId")]
    public virtual PlatformTool? PlatformTool { get; set; }

    /// <summary>
    /// Gets or sets the ID of the custom tool, when the connector is a custom tool.
    /// </summary>
    public Guid? ToolId { get; set; }

    /// <summary>
    /// Navigation property that links to the custom tool.
    /// </summary>
    [ForeignKey("ToolId")]
    public virtual Tool? Tool { get; set; }

    /// <summary>
    /// Gets or sets the ID of the credential the user attached to this connector.
    /// </summary>
    public Guid? CredentialId { get; set; }

    /// <summary>
    /// Navigation property that links to the attached credential.
    /// </summary>
    [ForeignKey("CredentialId")]
    public virtual VaultCredential? Credential { get; set; }

    /// <summary>
    /// Gets or sets the server-selected authentication method for this connector
    /// (<c>oauth_2</c>, <c>api_key</c>, <c>bot_token</c> or <c>none</c>).
    /// </summary>
    [MaxLength(32)]
    public string? AuthMethod { get; set; }

    /// <summary>
    /// Gets or sets the tenant OAuth app credential that backs an OAuth connection.
    /// </summary>
    public Guid? SourceTenantCredentialId { get; set; }

    /// <summary>
    /// Navigation property that links to the tenant OAuth app credential.
    /// </summary>
    [ForeignKey("SourceTenantCredentialId")]
    public virtual VaultCredential? SourceTenantCredential { get; set; }

    /// <summary>
    /// Gets or sets the last connection or cleanup failure code, if any.
    /// </summary>
    [MaxLength(64)]
    public string? ConnectionErrorCode { get; set; }

    /// <summary>
    /// Gets or sets when the last connection or cleanup failure was recorded.
    /// </summary>
    public DateTimeOffset? ConnectionErrorOn { get; set; }

    /// <summary>
    /// Gets or sets the actions and approval modes, stored as <c>[{action, approval}]</c> JSON.
    /// </summary>
    [Column(TypeName = "jsonb")]
    public JsonDocument? Actions { get; set; }

    /// <summary>
    /// Gets or sets whether the connector is active in the user's catalog.
    /// </summary>
    public bool IsActive { get; set; } = true;

    /// <summary>
    /// Gets or sets the ID of the user who created the record.
    /// </summary>
    public Guid CreatedByUserId { get; set; }

    /// <summary>
    /// Gets or sets the WorkspaceUser who created the record.
    /// </summary>
    [ForeignKey("CreatedByUserId")]
    public virtual WorkspaceUser? CreatedByUser { get; set; }

    /// <summary>
    /// Gets or sets the date and time when the record was created.
    /// </summary>
    public DateTimeOffset CreatedOn { get; set; } = DateTimeOffset.UtcNow;

    /// <summary>
    /// Gets or sets the concurrency version.
    /// </summary>
    [Timestamp]
    public uint Version { get; set; }
}
