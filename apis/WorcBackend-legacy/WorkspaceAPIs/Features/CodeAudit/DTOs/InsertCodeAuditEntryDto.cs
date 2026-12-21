using System.Text.Json.Serialization;

namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A code sandbox run's audit entry posted by the LLM Pipeline. The tenant and user come
/// from the caller's sign-in token, never from the body.
/// </summary>
public class InsertCodeAuditEntryDto
{
    /// <summary>
    /// Gets or sets the id the LLM Pipeline generated for this run, so a retried upload is stored once.
    /// </summary>
    [JsonPropertyName("entry_id")]
    public Guid? EntryId { get; set; }

    /// <summary>
    /// Gets or sets the conversation the run belonged to.
    /// </summary>
    [JsonPropertyName("conversation_id")]
    public Guid? ConversationId { get; set; }

    /// <summary>
    /// Gets or sets the short sandbox container identifier (max length 64).
    /// </summary>
    [JsonPropertyName("sandbox_id")]
    [StringLength(64)]
    public string? SandboxId { get; set; }

    /// <summary>
    /// Gets or sets the code that ran.
    /// </summary>
    [JsonPropertyName("code")]
    public string? Code { get; set; }

    /// <summary>
    /// Gets or sets whether the reported code was truncated before posting.
    /// </summary>
    [JsonPropertyName("code_truncated")]
    public bool CodeTruncated { get; set; }

    /// <summary>
    /// Gets or sets the run outcome: success, error, timeout, oom or output_limit (max length 32).
    /// </summary>
    [JsonPropertyName("outcome")]
    [StringLength(32)]
    public string? Outcome { get; set; }

    /// <summary>
    /// Gets or sets the process exit code when the run produced one.
    /// </summary>
    [JsonPropertyName("exit_code")]
    public int? ExitCode { get; set; }

    /// <summary>
    /// Gets or sets whether the run timed out.
    /// </summary>
    [JsonPropertyName("timed_out")]
    public bool TimedOut { get; set; }

    /// <summary>
    /// Gets or sets whether the run was killed for running out of memory.
    /// </summary>
    [JsonPropertyName("oom_killed")]
    public bool OomKilled { get; set; }

    /// <summary>
    /// Gets or sets whether the run stopped after hitting the output limit.
    /// </summary>
    [JsonPropertyName("output_limit_hit")]
    public bool OutputLimitHit { get; set; }

    /// <summary>
    /// Gets or sets how long the run took, in milliseconds.
    /// </summary>
    [JsonPropertyName("duration_ms")]
    public int? DurationMs { get; set; }

    /// <summary>
    /// Gets or sets whether the sandbox workspace was reset during the run.
    /// </summary>
    [JsonPropertyName("workspace_reset")]
    public bool WorkspaceReset { get; set; }

    /// <summary>
    /// Gets or sets the short failure code when the run failed (max length 500).
    /// </summary>
    [JsonPropertyName("error")]
    [StringLength(500)]
    public string? Error { get; set; }

    /// <summary>
    /// Gets or sets the names of files the run produced.
    /// </summary>
    [JsonPropertyName("files")]
    public List<string>? Files { get; set; }
}
