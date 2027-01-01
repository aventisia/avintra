namespace WorkspaceAPIs.DTOs;

/// <summary>
/// One row of the code audit CSV export. Property order sets the column order; display
/// names set the header row.
/// </summary>
public class CodeAuditEntryExportDto
{
    /// <summary>
    /// Gets or sets the run time in UTC.
    /// </summary>
    [Display(Name = "Timestamp (UTC)")]
    public required string Timestamp { get; set; }

    /// <summary>
    /// Gets or sets the person's display name.
    /// </summary>
    [Display(Name = "Person")]
    public required string Person { get; set; }

    /// <summary>
    /// Gets or sets the person's user name.
    /// </summary>
    [Display(Name = "User name")]
    public string? UserName { get; set; }

    /// <summary>
    /// Gets or sets the conversation identifier.
    /// </summary>
    [Display(Name = "Conversation id")]
    public Guid? ConversationId { get; set; }

    /// <summary>
    /// Gets or sets the conversation title.
    /// </summary>
    [Display(Name = "Conversation title")]
    public string? ConversationTitle { get; set; }

    /// <summary>
    /// Gets or sets the automation's name for code an automation ran.
    /// </summary>
    [Display(Name = "Automation")]
    public string? AutomationName { get; set; }

    /// <summary>
    /// Gets or sets the automation run identifier.
    /// </summary>
    [Display(Name = "Run id")]
    public Guid? JobId { get; set; }

    /// <summary>
    /// Gets or sets the run outcome.
    /// </summary>
    public required string Outcome { get; set; }

    /// <summary>
    /// Gets or sets the process exit code when the run produced one.
    /// </summary>
    [Display(Name = "Exit code")]
    public int? ExitCode { get; set; }

    /// <summary>
    /// Gets or sets whether the run timed out.
    /// </summary>
    [Display(Name = "Timed out")]
    public bool TimedOut { get; set; }

    /// <summary>
    /// Gets or sets whether the run was killed for running out of memory.
    /// </summary>
    [Display(Name = "OOM killed")]
    public bool OomKilled { get; set; }

    /// <summary>
    /// Gets or sets whether the run stopped after hitting the output limit.
    /// </summary>
    [Display(Name = "Output limit hit")]
    public bool OutputLimitHit { get; set; }

    /// <summary>
    /// Gets or sets how long the run took, in milliseconds.
    /// </summary>
    [Display(Name = "Duration (ms)")]
    public int? DurationMs { get; set; }

    /// <summary>
    /// Gets or sets the short sandbox container identifier.
    /// </summary>
    [Display(Name = "Sandbox id")]
    public string? SandboxId { get; set; }

    /// <summary>
    /// Gets or sets the SHA-256 digest of the stored redacted code.
    /// </summary>
    [Display(Name = "Code SHA-256")]
    public required string CodeSha256 { get; set; }

    /// <summary>
    /// Gets or sets whether the stored code was truncated.
    /// </summary>
    [Display(Name = "Code truncated")]
    public bool CodeTruncated { get; set; }

    /// <summary>
    /// Gets or sets whether the sandbox workspace was reset during the run.
    /// </summary>
    [Display(Name = "Workspace reset")]
    public bool WorkspaceReset { get; set; }

    /// <summary>
    /// Gets or sets the produced file names, one per line.
    /// </summary>
    public required string Files { get; set; }

    /// <summary>
    /// Gets or sets the input names, one per line.
    /// </summary>
    [Display(Name = "Input names")]
    public required string InputNames { get; set; }

    /// <summary>
    /// Gets or sets the redacted code that ran.
    /// </summary>
    public required string Code { get; set; }

    /// <summary>
    /// Gets or sets the short failure code when the run failed.
    /// </summary>
    public string? Error { get; set; }
}
