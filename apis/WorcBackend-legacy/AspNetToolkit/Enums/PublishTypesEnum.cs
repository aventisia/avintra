namespace AspNetToolkit.Enums;

/// <summary>
/// Specifies the different types of entities that can be published.
/// </summary>
public enum PublishTypesEnum
{
    /// <summary>
    /// A standalone agent that can be published.
    /// </summary>
    Agent,

    ChatAgent,

    /// <summary>
    /// A reusable template based on an agent.
    /// </summary>
    AgentTemplate,

    /// <summary>
    /// A voice agent that can be published.
    /// </summary>
    VoiceAgent
}
