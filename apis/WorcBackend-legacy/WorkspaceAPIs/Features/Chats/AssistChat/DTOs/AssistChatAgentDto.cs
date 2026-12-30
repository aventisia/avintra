namespace WorkspaceAPIs.DTOs;

/// <summary>
/// A published chat agent as a Home chat runs it: its name, description, configured model and default actions.
/// </summary>
public class AssistChatAgentDto
{
    /// <summary>
    /// Gets or sets the unique identifier of the flow version.
    /// </summary>
    public Guid FlowVersionId { get; set; }

    /// <summary>
    /// Gets or sets the agent's name. Max-255 characters.
    /// </summary>
    public required string Name { get; set; }

    /// <summary>
    /// Gets or sets the agent's description. Max-500 characters.
    /// </summary>
    public string? Description { get; set; }

    /// <summary>
    /// Gets or sets the LiteLLM provider of the agent's configured model, or null when unreadable.
    /// </summary>
    public string? ModelProvider { get; set; }

    /// <summary>
    /// Gets or sets the agent's configured model, or null when unreadable.
    /// </summary>
    public string? ModelId { get; set; }

    /// <summary>
    /// Gets or sets the default actions configured for the chat agent.
    /// </summary>
    public List<string> DefaultActions { get; set; } = [];

    /// <summary>
    /// Gets or sets the skill names configured on the Chat AI node.
    /// </summary>
    public List<string> Skills { get; set; } = [];

    /// <summary>
    /// Gets or sets whether the agent has the built-in "Run Python" action.
    /// </summary>
    public bool RunsPython { get; set; }
}
