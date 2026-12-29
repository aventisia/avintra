namespace WorkspaceAPIs.Entities;

/// <summary>
/// Represents a saved script that rebuilds a landing chat's files from freshly read data.
/// </summary>
[Table("chat_automations")]
public class ChatAutomation : BaseEntity, IMustHaveTenant
{
    /// <summary>
    /// Gets or sets the tenant record's primary key for global filter (multi tenancy architecture).
    /// </summary>
    public Guid TenantId { get; set; }

    /// <summary>
    /// Gets or sets the ID of the space this automation belongs to; null for the "Central" space.
    /// </summary>
    public Guid? SpaceId { get; set; }

    /// <summary>
    /// Gets or sets the ID of the conversation this automation belongs to.
    /// </summary>
    public required Guid ConversationId { get; set; }

    /// <summary>
    /// Gets or sets the conversation this automation belongs to.
    /// </summary>
    [ForeignKey("ConversationId")]
    public virtual Conversation? Conversation { get; set; }

    /// <summary>
    /// Gets or sets the script, its data sources and its inputs as JSON.
    /// </summary>
    public required string Definition { get; set; }

    /// <summary>
    /// Gets or sets the covered files as JSON: the chat file name and the path the script writes.
    /// </summary>
    public required string Files { get; set; }

    /// <summary>
    /// Gets or sets the last successful run's details as JSON, or null when there is none.
    /// </summary>
    public string? LatestRun { get; set; }

    /// <summary>
    /// Gets or sets the last successful run's file contents as JSON, or null when there is none.
    /// </summary>
    public string? LatestRunContent { get; set; }
}
