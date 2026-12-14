namespace WorkspaceAPIs.Enums;

/// <summary>
/// Identifies the public channel that started a voice conversation.
/// </summary>
public enum ConversationVoiceSourceEnum
{
    /// <summary>
    /// A call started from Studio or Workspace.
    /// </summary>
    Studio,

    /// <summary>
    /// A call that arrived on a mapped tenant phone number.
    /// </summary>
    PhoneInbound,

    /// <summary>
    /// A call placed by an authenticated Workspace user to a phone number.
    /// </summary>
    PhoneOutbound,

    /// <summary>
    /// A call started from the embedded web widget.
    /// </summary>
    Widget,
}
