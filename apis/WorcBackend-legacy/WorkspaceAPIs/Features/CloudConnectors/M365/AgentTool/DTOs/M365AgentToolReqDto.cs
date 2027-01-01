namespace WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;

/// <summary>
/// One Microsoft 365 action an agent's model asked to run.
/// </summary>
public class M365AgentToolReqDto
{
    /// <summary>
    /// Gets or sets the flow version, or flow, of the agent that is running.
    /// </summary>
    [RequiredGuid]
    public Guid AgentId { get; set; }

    /// <summary>
    /// Gets or sets the built-in tool name.
    /// </summary>
    [Required]
    public string Tool { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the action of the tool.
    /// </summary>
    [Required]
    public string Action { get; set; } = string.Empty;

    /// <summary>
    /// Gets or sets the mailbox or site to act on. Optional when the agent has only one.
    /// </summary>
    public string? Address { get; set; }

    /// <summary>
    /// Gets or sets the arguments the model supplied for the action.
    /// </summary>
    public Dictionary<string, JsonElement> Arguments { get; set; } = [];
}
