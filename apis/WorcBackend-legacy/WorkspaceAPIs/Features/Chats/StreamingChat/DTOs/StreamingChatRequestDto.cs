using System.Text.Json.Serialization;

namespace WorkspaceAPIs.Features.Chats.StreamingChat.DTOs;

/// <summary>
/// Incoming request for a streaming chat completion against a Chat Agent flow or
/// the agent-less workspace landing chat. The Chat AI node configuration
/// (model/prompt/tools/skills) is resolved server-side from the flow version's
/// ReactFlow object, so the client only needs to send the conversation context.
/// </summary>
public class StreamingChatRequestDto
{
    /// <summary>Flow version that owns the Chat AI node configuration; null for the agent-less landing chat.</summary>
    public Guid? FlowVersionId { get; set; }

    /// <summary>
    /// Existing conversation id, or null to allocate a new one.
    /// Persisted conversations use this to keep context across turns.
    /// </summary>
    public Guid? ConversationId { get; set; }

    /// <summary>
    /// Ordered chat messages already exchanged (excluding the current user turn,
    /// which is passed separately as <see cref="UserInput"/>). Used to seed history
    /// when no conversation_id is provided or the checkpoint is empty.
    /// </summary>
    public List<ChatMessageItem>? ThreadMessages { get; set; }

    /// <summary>The latest user message text.</summary>
    public string? UserInput { get; set; }

    /// <summary>Base64 / data-URL or http(s) file references to attach to the current turn.</summary>
    public List<string>? Files { get; set; }

    /// <summary>
    /// When true, the conversation is kept in-memory only (Studio test panel).
    /// When false (Assist), messages are persisted to the workspace DB.
    /// </summary>
    [JsonPropertyName("isTempChat")]
    public bool IsTempChat { get; set; }

    /// <summary>LiteLLM provider selected for this turn; overrides the node configuration when the model is also set.</summary>
    public string? ModelProvider { get; set; }

    /// <summary>Model id selected for this turn; overrides the node configuration when the provider is also set.</summary>
    public string? ModelId { get; set; }

    /// <summary>
    /// Credential name the picker showed for the selected model. Advisory only:
    /// the credential is resolved server-side from the tenant vault.
    /// </summary>
    public string? CredentialName { get; set; }

    /// <summary>
    /// Landing chat only: how long a reasoning model thinks (low, medium or high).
    /// Null or any other value keeps the model's default.
    /// </summary>
    public string? ReasoningEffort { get; set; }

    /// <summary>
    /// Landing chat only: lets a model that supports it search the web for this message.
    /// </summary>
    public bool WebSearch { get; set; }

    /// <summary>
    /// Keeps the variables of this chat's Python runs for its next run. Only chats that can run code use it.
    /// </summary>
    public bool KeepVariables { get; set; }

    /// <summary>
    /// Workspace pages the user can open, offered to the landing chat's navigate tool.
    /// Advisory only: the client re-checks every route before showing it.
    /// </summary>
    public List<ChatDestinationItem>? Destinations { get; set; }

    /// <summary>
    /// Regenerate or edit: the stored turns after this many user turns are dropped
    /// before the landing chat answers again. Null keeps the history.
    /// </summary>
    public int? KeepUserTurns { get; set; }

    /// <summary>
    /// Landing chat only: the Blueprint the user clicked Create on. The turn then only builds that automation.
    /// </summary>
    [MaxLength(20_000)]
    public string? BuildBlueprint { get; set; }

    /// <summary>Landing chat only: explicit `/skill` names picked for this turn; validated server-side.</summary>
    public List<string>? SkillNames { get; set; }

    /// <summary>Landing chat only: connector catalog entries switched on for this turn; re-validated server-side.</summary>
    public List<Guid>? ConnectorIds { get; set; }

    /// <summary>Landing chat only: connector catalog entries mentioned with @; re-validated server-side.</summary>
    public List<Guid>? MentionedConnectorIds { get; set; }
}

/// <summary>A Workspace page the landing chat can send the user to.</summary>
public class ChatDestinationItem
{
    public string Route { get; set; } = string.Empty;
    public string Label { get; set; } = string.Empty;
}

/// <summary>A single role/content message in a conversation thread.</summary>
public class ChatMessageItem
{
    public string Role { get; set; } = string.Empty;
    public string Content { get; set; } = string.Empty;
}
