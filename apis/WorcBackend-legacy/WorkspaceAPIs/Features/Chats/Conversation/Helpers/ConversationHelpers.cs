using System.Net;

namespace WorkspaceAPIs.Helpers;

public static partial class ConversationHelpers
{
    public const int LandingTitleMaxLength = 80;
    public const int ConversationTitleMaxLength = 200;

    private const int DerivedAgentTitleMaxLength = 120;
    private const string AgentTitleSeparator = " · ";
    private const string UntitledLandingTitle = "Untitled chat";

    [GeneratedRegex("<attachment name=\"([^\"]*)\">\\n[\\s\\S]*?\\n</attachment>")]
    private static partial Regex AttachmentBlockRegex();

    [GeneratedRegex("\\s+")]
    private static partial Regex WhitespaceRegex();

    /// <summary>
    /// Builds a landing conversation title from its first user message: the text without inlined
    /// attachments, else the first attachment's name, shortened at a word boundary.
    /// </summary>
    public static string BuildLandingTitle(string? userInput)
    {
        var input = userInput ?? "";
        var text = WhitespaceRegex().Replace(AttachmentBlockRegex().Replace(input, " "), " ").Trim();
        if (text.Length == 0)
        {
            var attachment = AttachmentBlockRegex().Match(input);
            text = attachment.Success ? WebUtility.HtmlDecode(attachment.Groups[1].Value).Trim() : "";
        }
        if (text.Length == 0)
            return UntitledLandingTitle;
        if (text.Length <= LandingTitleMaxLength)
            return text;

        var cut = text[..LandingTitleMaxLength];
        var lastSpace = cut.LastIndexOf(' ');
        return (lastSpace > LandingTitleMaxLength / 2 ? cut[..lastSpace] : cut).TrimEnd() + "…";
    }

    /// <summary>
    /// Builds an agent chat title as `Agent name · chat title`, replacing any
    /// existing leading prefix when the agent is renamed. Returns the agent name when there is no chat title.
    /// </summary>
    public static string BuildAgentConversationTitle(string? agentName, string? title)
    {
        var name = agentName?.Trim() ?? string.Empty;
        var text = title?.Trim() ?? string.Empty;
        if (text.Length == 0)
            return name;
        if (name.Length == 0)
            return text;

        var prefix = $"{name}{AgentTitleSeparator}";
        if (text.StartsWith(prefix, StringComparison.Ordinal))
            return text;

        var separatorIndex = text.IndexOf(AgentTitleSeparator, StringComparison.Ordinal);
        if (separatorIndex >= 0)
        {
            text = text[(separatorIndex + AgentTitleSeparator.Length)..].TrimStart();
            if (text.Length == 0)
                return name;
        }

        return prefix + text;
    }

    /// <summary>
    /// Shortens an agent chat's latest message title at a word boundary.
    /// </summary>
    public static string ShortenConversationTitle(string? title)
    {
        var text = title?.Trim() ?? string.Empty;
        if (text.Length <= DerivedAgentTitleMaxLength)
            return text;

        var cut = text[..DerivedAgentTitleMaxLength];
        var lastSpace = cut.LastIndexOf(' ');
        return (lastSpace > DerivedAgentTitleMaxLength / 2 ? cut[..lastSpace] : cut).TrimEnd() + "...";
    }

    /// <summary>
    /// Builds a conversation title: the stored title for agent-less chats, the prefixed
    /// agent name for chat agents, and the latest message for other agent types.
    /// </summary>
    public static string BuildConversationTitle(
        Guid? flowVersionId,
        FlowTypesEnum? flowType,
        string? agentName,
        string? title,
        string? latestMessage)
    {
        if (flowVersionId is null)
            return string.IsNullOrWhiteSpace(title) ? "Untitled Conversation" : title.Trim();

        if (flowType == FlowTypesEnum.ChatAgent)
        {
            var prefixed = BuildAgentConversationTitle(
                agentName,
                title ?? ShortenConversationTitle(latestMessage));
            return string.IsNullOrWhiteSpace(prefixed) ? "Untitled Conversation" : prefixed;
        }

        var latest = ShortenConversationTitle(latestMessage);
        return string.IsNullOrWhiteSpace(latest) ? "Untitled Conversation" : latest;
    }

    /// <summary>
    /// Caps a stored chat title at the conversation title column's limit, keeping an ellipsis chip.
    /// </summary>
    public static string CapConversationTitle(string title)
    {
        var text = title.Trim();
        if (text.Length <= ConversationTitleMaxLength)
            return text;

        var cut = text[..(ConversationTitleMaxLength - 3)];
        if (cut.Length > 0 && char.IsHighSurrogate(cut[^1]))
            cut = cut[..^1];
        var lastSpace = cut.LastIndexOf(' ');
        return ((lastSpace > cut.Length / 2 ? cut[..lastSpace] : cut).TrimEnd() + "...");
    }
}
