using WorkspaceAPIs.Features.CloudConnectors.M365.Outlook;

namespace WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;

/// <summary>
/// Builds the Outlook connector request for a model's call.
/// </summary>
public static class M365OutlookAgentToolHelpers
{
    private const int MaxPageSize = 50;

    /// <summary>
    /// Returns whether the action may only touch a draft, which Graph itself does not check.
    /// </summary>
    public static bool ActsOnDraftsOnly(M365OutlookActionsEnum action)
        => action is M365OutlookActionsEnum.UpdateDraftEmail or M365OutlookActionsEnum.DeleteDraftEmail;

    /// <summary>
    /// Refuses unless the Graph message is a draft.
    /// </summary>
    public static void EnsureDraft(JsonDocument message)
    {
        if (!message.RootElement.TryGetProperty("isDraft", out var isDraft) || isDraft.ValueKind != JsonValueKind.True)
        {
            throw new M365AgentToolException("That message is not a draft in this mailbox.");
        }
    }

    /// <summary>
    /// Maps a tool action to the connector action and a payload holding only the inputs the tool offers.
    /// </summary>
    public static (M365OutlookActionsEnum Action, Dictionary<string, object> Payload) BuildRequest(
        string action,
        string mailbox,
        IReadOnlyDictionary<string, JsonElement> arguments)
    {
        // IMPORTANT NOTE: only these shapes of mailbox, message id and draft id are accepted, so a model's
        // call stays inside the chosen mailbox.
        if (!Regex.IsMatch(mailbox, @"^[^\s/\\?#%]+@[^\s/\\?#%]+\z"))
        {
            throw new M365AgentToolException($"'{mailbox}' is not a mailbox address.");
        }

        var payload = new Dictionary<string, object>();

        void Copy(string argument, string key)
        {
            if (M365AgentToolHelpers.ReadText(arguments, argument) is { Length: > 0 } value)
            {
                payload[key] = value;
            }
        }

        void CopyMessage()
        {
            Copy("to", "to");
            Copy("cc", "cc");
            Copy("bcc", "bcc");
            Copy("subject", "subject");
            Copy("content", "content");
            Copy("content_type", "contentType");
            Copy("importance", "importance");
        }

        void Id(string argument, string key)
        {
            var value = M365AgentToolHelpers.RequireText(arguments, argument);
            payload[key] = Regex.IsMatch(value, @"^[A-Za-z0-9_\-=+]+\z")
                ? value
                : throw new M365AgentToolException($"'{argument}' is not a valid id. Use an id returned by a list action.");
        }

        void Folder()
        {
            var value = M365AgentToolHelpers.RequireText(arguments, "folder_name");
            payload["folderName"] = value.Split('/').Any(segment => segment.Trim() is "." or "..")
                ? throw new M365AgentToolException("'folder_name' is not a valid folder name.")
                : value;
        }

        void Number(string argument, int minimum, int maximum)
        {
            if (int.TryParse(M365AgentToolHelpers.ReadText(arguments, argument), out var value))
            {
                payload[argument] = Math.Clamp(value, minimum, maximum);
            }
        }

        void Page()
        {
            Number("top", 1, MaxPageSize);
            Number("skip", 0, int.MaxValue);
        }

        M365OutlookActionsEnum connectorAction;
        switch (action.ToLowerInvariant())
        {
            case "send_email":
                connectorAction = M365OutlookActionsEnum.SendEmail;
                M365AgentToolHelpers.RequireText(arguments, "to");
                CopyMessage();
                break;
            case "reply_email":
                connectorAction = M365OutlookActionsEnum.ReplyEmail;
                Id("message_id", "messageId");
                Copy("comment", "comment");
                payload["replyType"] = M365AgentToolHelpers.ReadText(arguments, "reply_all") == "true" ? "ReplyAll" : "Reply";
                break;
            case "forward_email":
                connectorAction = M365OutlookActionsEnum.ForwardEmail;
                Id("message_id", "messageId");
                M365AgentToolHelpers.RequireText(arguments, "to");
                Copy("to", "to");
                Copy("cc", "cc");
                Copy("bcc", "bcc");
                Copy("comment", "comment");
                Copy("subject", "Subject");
                payload["SubjectMode"] = payload.ContainsKey("Subject") ? "Replace" : "KeepOriginal";
                break;
            case "create_draft_email":
                connectorAction = M365OutlookActionsEnum.CreateDraftEmail;
                CopyMessage();
                break;
            case "update_draft_email":
                connectorAction = M365OutlookActionsEnum.UpdateDraftEmail;
                Id("draft_id", "draftId");
                CopyMessage();
                break;
            case "delete_draft_email":
                connectorAction = M365OutlookActionsEnum.DeleteDraftEmail;
                Id("draft_id", "draftId");
                break;
            case "send_draft_email":
                connectorAction = M365OutlookActionsEnum.SendDraftEmail;
                Id("draft_id", "draftId");
                break;
            case "get_emails":
                connectorAction = M365OutlookActionsEnum.GetEmails;
                if (M365AgentToolHelpers.ReadText(arguments, "folder_name").Length > 0)
                {
                    Folder();
                }

                Copy("unread_only", "unreadOnly");
                Copy("has_attachments", "hasAttachments");
                Copy("subject_contains", "subjectContains");
                Copy("from_address", "fromAddress");
                Copy("received_after", "receivedDateTimeGe");
                Copy("received_before", "receivedDateTimeLe");
                Page();
                break;
            case "get_email_by_id":
                connectorAction = M365OutlookActionsEnum.GetEmailById;
                Id("message_id", "messageId");
                break;
            case "get_emails_by_folder_name":
                connectorAction = M365OutlookActionsEnum.GetEmailsByFolderName;
                Folder();
                Page();
                break;
            case "move_email_to_folder":
                connectorAction = M365OutlookActionsEnum.MoveEmailToFolder;
                Id("message_id", "messageId");
                Folder();
                break;
            case "update_email_properties":
                connectorAction = M365OutlookActionsEnum.UpdateAllEmailProperties;
                Id("message_id", "messageId");
                // IMPORTANT NOTE: the connector always writes isRead, so a missing value would mark the email unread.
                payload["isRead"] = M365AgentToolHelpers.RequireText(arguments, "is_read");
                Copy("flag_status", "flagStatus");
                Copy("importance", "importance");
                if (arguments.TryGetValue("categories", out var categories) && categories.ValueKind == JsonValueKind.Array)
                {
                    payload["categories"] = categories.EnumerateArray().Select(category => category.ToString()).ToList();
                }

                break;
            case "get_mail_folders":
                connectorAction = M365OutlookActionsEnum.GetMailFolders;
                Copy("include_hidden_folders", "includeHiddenFolders");
                Page();
                break;
            case "get_mail_folder_by_name":
                connectorAction = M365OutlookActionsEnum.GetMailFolderByName;
                Folder();
                break;
            case "create_mail_folder":
                connectorAction = M365OutlookActionsEnum.CreateMailFolder;
                M365AgentToolHelpers.RequireText(arguments, "display_name");
                Copy("display_name", "displayName");
                break;
            case "rename_mail_folder":
                connectorAction = M365OutlookActionsEnum.RenameMailFolder;
                Folder();
                M365AgentToolHelpers.RequireText(arguments, "display_name");
                Copy("display_name", "displayName");
                break;
            case "delete_mail_folder":
                connectorAction = M365OutlookActionsEnum.DeleteMailFolder;
                Folder();
                break;
            default:
                throw new M365AgentToolException($"Unknown Outlook action '{action}'.");
        }

        payload["mailboxAddress"] = mailbox;
        return (connectorAction, payload);
    }
}
