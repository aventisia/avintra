namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A published chat agent as a Home chat runs it: its name and configured model.
/// </summary>
public class AssistChatAgentDto
{
    /// <summary>
    /// Gets or sets the unique identifier of the flow version.
    /// </summary>
    public Guid FlowVersionId { get; set; }

    /// <summary>
    /// Gets or sets the agent's name.
    /// </summary>
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the LiteLLM provider of the agent's configured model, or null when unreadable.
    /// </summary>
    public string? ModelProvider { get; set; }

    /// <summary>
    /// Gets or sets the agent's configured model, or null when unreadable.
    /// </summary>
    public string? ModelId { get; set; }
}
