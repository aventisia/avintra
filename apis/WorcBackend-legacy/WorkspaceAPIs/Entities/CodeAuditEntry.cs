namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents one code sandbox run in a workspace's audit trail.
/// </summary>
[Table("audit_CodeAuditEntries")]
public class CodeAuditEntry
{
    /// <summary>
    /// Gets or sets the unique identifier of the entry.
    /// </summary>
    [Key]
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets the tenant that owns the entry.
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the id the LLM Pipeline generated for the run, unique per tenant, so a retried upload is stored once.
    /// </summary>
    public Guid? ClientEntryId { get; set; }

    /// <summary>
    /// Gets or sets the user who ran the code.
    /// </summary>
    public Guid UserId { get; set; }

    /// <summary>
    /// Gets or sets the conversation the run belonged to.
    /// </summary>
    public Guid? ConversationId { get; set; }

    /// <summary>
    /// Gets or sets the automation run that asked for the code; null for chat code.
    /// </summary>
    public Guid? JobId { get; set; }

    /// <summary>
    /// Gets or sets the automation's name when the code ran.
    /// </summary>
    [MaxLength(255)]
    public string? AutomationName { get; set; }

    /// <summary>
    /// Gets or sets the short sandbox container identifier (max length 64).
    /// </summary>
    [MaxLength(64)]
    public string? SandboxId { get; set; }

    /// <summary>
    /// Gets or sets when the run happened, in UTC.
    /// </summary>
    public DateTimeOffset Timestamp { get; set; } = DateTimeOffset.UtcNow;

    /// <summary>
    /// Gets or sets the SHA-256 digest of the stored redacted code (max length 64).
    /// </summary>
    [MaxLength(64)]
    public string CodeSha256 { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the redacted code that ran, capped at the audit limit.
    /// </summary>
    public string Code { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets whether the stored code was truncated.
    /// </summary>
    public bool CodeTruncated { get; set; }

    /// <summary>
    /// Gets or sets the run outcome: success, error, timeout, oom or output_limit (max length 32).
    /// </summary>
    [MaxLength(32)]
    public string Outcome { get; set; } = "error";

    /// <summary>
    /// Gets or sets the process exit code when the run produced one.
    /// </summary>
    public int? ExitCode { get; set; }

    /// <summary>
    /// Gets or sets whether the run timed out.
    /// </summary>
    public bool TimedOut { get; set; }

    /// <summary>
    /// Gets or sets whether the run was killed for running out of memory.
    /// </summary>
    public bool OomKilled { get; set; }

    /// <summary>
    /// Gets or sets whether the run stopped after hitting the output limit.
    /// </summary>
    public bool OutputLimitHit { get; set; }

    /// <summary>
    /// Gets or sets how long the run took, in milliseconds.
    /// </summary>
    public int? DurationMs { get; set; }

    /// <summary>
    /// Gets or sets whether the sandbox workspace was reset during the run.
    /// </summary>
    public bool WorkspaceReset { get; set; }

    /// <summary>
    /// Gets or sets the short failure code when the run failed (max length 500).
    /// </summary>
    [MaxLength(500)]
    public string? Error { get; set; }

    /// <summary>
    /// Gets or sets the names of the files the run produced, never their contents.
    /// </summary>
    public List<string> Files { get; set; } = new();

    /// <summary>
    /// Gets or sets the names of the inputs an automation gave the code, never their values.
    /// </summary>
    public List<string> InputNames { get; set; } = new();
}
