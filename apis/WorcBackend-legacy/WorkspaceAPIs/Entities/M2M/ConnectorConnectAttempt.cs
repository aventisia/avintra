namespace WorkspaceAPIs.Entities;

/// <summary>
/// Tracks one personal connector's short-lived connect attempt and rate-limit window.
/// </summary>
[Table("ai_ConnectorConnectAttempts")]
public class ConnectorConnectAttempt : IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the record identifier.
    /// </summary>
    [Key]
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets the tenant identifier.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the owning user identifier.
    /// </summary>
    public Guid UserId { get; set; }

    /// <summary>
    /// Gets or sets the catalog entry this attempt belongs to.
    /// </summary>
    public Guid UserToolId { get; set; }

    /// <summary>
    /// Navigation property that links to the catalog entry.
    /// </summary>
    [ForeignKey("UserToolId")]
    public virtual User_Tool? UserTool { get; set; }

    /// <summary>
    /// Gets or sets the authentication method of the pending attempt
    /// (<c>oauth_2</c>, <c>api_key</c>, <c>bot_token</c> or <c>none</c>).
    /// </summary>
    [MaxLength(32)]
    public string AuthMethod { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the source tenant OAuth app credential identifier.
    /// </summary>
    public Guid? SourceTenantCredentialId { get; set; }

    /// <summary>
    /// Gets or sets the credential identifier reserved before OAuth consent completes.
    /// </summary>
    public Guid? PendingCredentialId { get; set; }

    /// <summary>
    /// Gets or sets credential identifiers whose deletion failed and must be retried.
    /// </summary>
    [Column(TypeName = "jsonb")]
    public List<Guid> PendingCleanupCredentialIds { get; set; } = [];

    /// <summary>
    /// Gets or sets the attempt status: <c>pending</c>, <c>failed</c>, <c>consumed</c> or <c>cleanup_pending</c>.
    /// </summary>
    [MaxLength(32)]
    public string Status { get; set; } = "pending";

    /// <summary>
    /// Gets or sets the pending OAuth consent URL.
    /// </summary>
    [MaxLength(2048)]
    public string? ConnectUrl { get; set; }

    /// <summary>
    /// Gets or sets when the pending attempt expires.
    /// </summary>
    public DateTimeOffset? ExpiresAt { get; set; }

    /// <summary>
    /// Gets or sets the typed failure code of the last attempt, if any.
    /// </summary>
    [MaxLength(64)]
    public string? FailureCode { get; set; }

    /// <summary>
    /// Gets or sets the number of attempts started in the current rate-limit window.
    /// </summary>
    public int AttemptCount { get; set; }

    /// <summary>
    /// Gets or sets the start of the current rate-limit window.
    /// </summary>
    public DateTimeOffset WindowStartedOn { get; set; } = DateTimeOffset.UtcNow;

    /// <summary>
    /// Gets or sets when the last attempt was started.
    /// </summary>
    public DateTimeOffset? LastAttemptOn { get; set; }

    /// <summary>
    /// Gets or sets when the record was created.
    /// </summary>
    public DateTimeOffset CreatedOn { get; set; } = DateTimeOffset.UtcNow;

    /// <summary>
    /// Gets or sets when the record was last updated.
    /// </summary>
    public DateTimeOffset UpdatedOn { get; set; } = DateTimeOffset.UtcNow;

    /// <summary>
    /// Gets or sets the concurrency version.
    /// </summary>
    [Timestamp]
    public uint Version { get; set; }
}
