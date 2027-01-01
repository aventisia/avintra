namespace WorkspaceAPIs.DTOs;

/// <summary>
/// One code sandbox run with the redacted code.
/// </summary>
public class CodeAuditEntryDetailDto
{
    /// <summary>
    /// Gets or sets the unique identifier of the entry.
    /// </summary>
    public Guid Id { get; set; }

    /// <summary>
    /// Gets or sets when the run happened, in UTC.
    /// </summary>
    public DateTimeOffset Timestamp { get; set; }

    /// <summary>
    /// Gets or sets the user who ran the code.
    /// </summary>
    public Guid UserId { get; set; }

    /// <summary>
    /// Gets or sets the user's user name (max length 254).
    /// </summary>
    [StringLength(254)]
    public string? UserName { get; set; }

    /// <summary>
    /// Gets or sets the user's first name (max length 50).
    /// </summary>
    [StringLength(50)]
    public string? FirstName { get; set; }

    /// <summary>
    /// Gets or sets the user's last name (max length 50).
    /// </summary>
    [StringLength(50)]
    public string? LastName { get; set; }

    /// <summary>
    /// Gets or sets the conversation the run belonged to.
    /// </summary>
    public Guid? ConversationId { get; set; }

    /// <summary>
    /// Gets or sets the conversation title (max length 200).
    /// </summary>
    [StringLength(200)]
    public string? ConversationTitle { get; set; }

    /// <summary>
    /// Gets or sets the automation run that asked for the code; null for chat code.
    /// </summary>
    public Guid? JobId { get; set; }

    /// <summary>
    /// Gets or sets the automation's name when the code ran.
    /// </summary>
    [StringLength(255)]
    public string? AutomationName { get; set; }

    /// <summary>
    /// Gets or sets the short sandbox container identifier (max length 64).
    /// </summary>
    [StringLength(64)]
    public string? SandboxId { get; set; }

    /// <summary>
    /// Gets or sets the SHA-256 digest of the stored redacted code (max length 64).
    /// </summary>
    [StringLength(64)]
    public required string CodeSha256 { get; set; }

    /// <summary>
    /// Gets or sets the redacted code that ran.
    /// </summary>
    public required string Code { get; set; }

    /// <summary>
    /// Gets or sets whether the stored code was truncated.
    /// </summary>
    public bool CodeTruncated { get; set; }

    /// <summary>
    /// Gets or sets the run outcome (max length 32).
    /// </summary>
    [StringLength(32)]
    public required string Outcome { get; set; }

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
    [StringLength(500)]
    public string? Error { get; set; }

    /// <summary>
    /// Gets or sets the names of files the run produced, never their contents.
    /// </summary>
    public List<string> Files { get; set; } = new();

    /// <summary>
    /// Gets or sets the names of the inputs an automation gave the code, never their values.
    /// </summary>
    public List<string> InputNames { get; set; } = new();
}
