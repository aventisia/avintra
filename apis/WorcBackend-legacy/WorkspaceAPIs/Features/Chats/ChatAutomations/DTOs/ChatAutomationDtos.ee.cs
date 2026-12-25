namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A file an automation covers.
/// </summary>
public class ChatAutomationFileDto
{
    /// <summary>The chat file name; max 255 characters.</summary>
    [StringLength(255)]
    public required string Name { get; set; }

    /// <summary>The path the script writes, relative to its outputs folder; max 255 characters.</summary>
    [StringLength(255)]
    public required string OutputName { get; set; }
}

/// <summary>
/// A data source as shown to the owner.
/// </summary>
public class ChatAutomationSourceDto
{
    /// <summary>The assistant's description of the source.</summary>
    public required string Label { get; set; }

    /// <summary>Every connector read the source makes, the follow-up one included.</summary>
    public List<ChatAutomationReadDto> Reads { get; set; } = [];
}

/// <summary>
/// One connector read and what it asks for.
/// </summary>
public class ChatAutomationReadDto
{
    /// <summary>The connector action.</summary>
    public required string Tool { get; set; }

    /// <summary>The arguments as JSON, placeholders unresolved.</summary>
    public required string Arguments { get; set; }
}

/// <summary>
/// The last successful run.
/// </summary>
public class ChatAutomationLatestRunDto
{
    /// <summary>When the run finished.</summary>
    public DateTimeOffset RanAt { get; set; }

    /// <summary>How long the script ran, in milliseconds.</summary>
    public long DurationMs { get; set; }

    /// <summary>What the script printed.</summary>
    public string Stdout { get; set; } = string.Empty;

    /// <summary>The files the run produced.</summary>
    public List<ChatAutomationRunFileDto> Files { get; set; } = [];
}

/// <summary>
/// A file produced by a run.
/// </summary>
public class ChatAutomationRunFileDto
{
    /// <summary>The path the script wrote.</summary>
    public required string OutputName { get; set; }

    /// <summary>The file media type.</summary>
    public required string ContentType { get; set; }

    /// <summary>The file size in bytes.</summary>
    public long SizeBytes { get; set; }
}

/// <summary>
/// A saved automation as shown to the owner; the script is not included.
/// </summary>
public class ChatAutomationDto
{
    /// <summary>The automation ID.</summary>
    public Guid Id { get; set; }

    /// <summary>The covered files.</summary>
    public List<ChatAutomationFileDto> Files { get; set; } = [];

    /// <summary>The data sources each run reads.</summary>
    public List<ChatAutomationSourceDto> Sources { get; set; } = [];

    /// <summary>The last successful run, or null.</summary>
    public ChatAutomationLatestRunDto? LatestRun { get; set; }
}

/// <summary>
/// The automation the LLM Pipeline saves after a successful trial run.
/// </summary>
public class InsertChatAutomationDto
{
    /// <summary>The conversation that owns the files.</summary>
    [RequiredGuid]
    public Guid ConversationId { get; set; }

    /// <summary>The covered files.</summary>
    [MinLength(1)]
    [MaxLength(20)]
    public required List<ChatAutomationFileDto> Files { get; set; }

    /// <summary>The script, sources and inputs as JSON; max 400000 characters.</summary>
    [StringLength(400_000)]
    public required string Definition { get; set; }
}

/// <summary>
/// What the LLM Pipeline needs to run an automation now.
/// </summary>
public class ChatAutomationRunContextDto
{
    /// <summary>The conversation that owns the files.</summary>
    public Guid ConversationId { get; set; }

    /// <summary>The script, sources and inputs.</summary>
    public required JsonNode Definition { get; set; }

    /// <summary>The owner's connectors the sources name, resolved now.</summary>
    public List<object> Connectors { get; set; } = [];
}

/// <summary>
/// The outcome of one run.
/// </summary>
public class ChatAutomationRunDto
{
    /// <summary>"succeeded" or "failed".</summary>
    public required string Status { get; set; }

    /// <summary>Why the run failed, or null.</summary>
    public string? Error { get; set; }

    /// <summary>What the script printed.</summary>
    public string Stdout { get; set; } = string.Empty;

    /// <summary>How long the script ran, in milliseconds.</summary>
    public long DurationMs { get; set; }

    /// <summary>The automation after the run.</summary>
    public ChatAutomationDto? Automation { get; set; }
}

/// <summary>
/// One Latest run file with its content.
/// </summary>
public class ChatAutomationRunContentDto
{
    /// <summary>The file name.</summary>
    public required string Name { get; set; }

    /// <summary>The file media type.</summary>
    public required string ContentType { get; set; }

    /// <summary>The file size in bytes.</summary>
    public long SizeBytes { get; set; }

    /// <summary>The content as a data URL.</summary>
    public required string BlobPath { get; set; }
}
