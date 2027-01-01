using ExecutorLibrary.Helpers;
using ExecutorLibrary.Models;
using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;

/// <summary>
/// One saved Microsoft 365 tool entry of an agent.
/// </summary>
public sealed record M365AgentToolEntry(
    string Tool,
    string CredentialName,
    IReadOnlySet<string> Actions,
    IReadOnlyList<string> Addresses);

/// <summary>
/// A refusal or failure whose message is safe to give to the model.
/// </summary>
public sealed class M365AgentToolException(string message) : Exception(message);

/// <summary>
/// Describes the built-in application-access Outlook and SharePoint tools and reads their saved entries.
/// </summary>
public static class M365AgentToolHelpers
{
    public const string OutlookToolName = "avintra_m365_outlook";
    public const string SharePointToolName = "avintra_m365_sharepoint";
    public const string OutlookDisplayName = "Microsoft Outlook (application access)";
    public const string SharePointDisplayName = "Microsoft SharePoint (application access)";

    public static readonly Guid OutlookToolId = Guid.Parse("7c2f4a91-3d58-4f0e-9b6a-1e84c5d2a7f3");
    public static readonly Guid SharePointToolId = Guid.Parse("d4b8e615-92a7-4c3d-8f51-6a09b7c3e2d8");

    private static readonly (string Id, string Summary, string Description)[] OutlookOperations =
    [
        ("send_email", "Send Email", "Sends an email from the mailbox."),
        ("reply_email", "Reply to Email", "Replies to an email."),
        ("forward_email", "Forward Email", "Forwards an email."),
        ("create_draft_email", "Create Draft", "Creates a draft email."),
        ("update_draft_email", "Update Draft", "Updates a draft email."),
        ("delete_draft_email", "Delete Draft", "Deletes a draft email."),
        ("send_draft_email", "Send Draft", "Sends a draft email."),
        ("get_emails", "List Emails", "Lists emails."),
        ("get_email_by_id", "Get Email", "Retrieves one email."),
        ("get_emails_by_folder_name", "List Emails in Folder", "Lists the emails of one folder."),
        ("move_email_to_folder", "Move Email", "Moves an email to a folder."),
        ("update_email_properties", "Update Email", "Updates read state, flag, categories and importance."),
        ("get_mail_folders", "List Mail Folders", "Lists mail folders."),
        ("get_mail_folder_by_name", "Get Mail Folder", "Retrieves one mail folder."),
        ("create_mail_folder", "Create Mail Folder", "Creates a mail folder."),
        ("rename_mail_folder", "Rename Mail Folder", "Renames a mail folder."),
        ("delete_mail_folder", "Delete Mail Folder", "Deletes a mail folder."),
    ];

    private static readonly (string Id, string Summary, string Description)[] SharePointOperations =
    [
        ("get_site_by_path", "Get Site by Path", "Retrieves the site."),
        ("list_files_and_folders", "List Files and Folders", "Lists the files and folders of a folder."),
        ("get_file_by_path", "Get File by Path", "Retrieves the details of a file."),
        ("download_file", "Download File", "Reads the text of a file."),
        ("upload_file", "Upload File", "Writes a text file, replacing one with the same name."),
        ("update_file_properties", "Update File Properties", "Renames a file."),
        ("copy_file", "Copy File", "Copies a file."),
        ("move_file", "Move File", "Moves a file."),
        ("delete_file", "Delete File", "Deletes a file."),
        ("check_out_file", "Check Out File", "Checks a file out."),
        ("check_in_file", "Check In File", "Checks a file in."),
        ("get_file_versions", "Get File Version History", "Lists the versions of a file."),
    ];

    /// <summary>
    /// Returns whether the name belongs to one of the built-in Microsoft 365 tools.
    /// </summary>
    public static bool IsAgentToolName(string? name)
        => IsOutlook(name) || IsSharePoint(name);

    /// <summary>
    /// Returns whether the name is the built-in Outlook tool.
    /// </summary>
    public static bool IsOutlook(string? name)
        => string.Equals(name?.Trim(), OutlookToolName, StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// Returns whether the name is the built-in SharePoint tool.
    /// </summary>
    public static bool IsSharePoint(string? name)
        => string.Equals(name?.Trim(), SharePointToolName, StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// Gets the operations a built-in Microsoft 365 tool exposes.
    /// </summary>
    public static List<UsableToolOperationDto> GetOperations(string toolName)
        => (IsOutlook(toolName) ? OutlookOperations : SharePointOperations)
            .Select(operation => new UsableToolOperationDto
            {
                OperationId = operation.Id,
                Summary = operation.Summary,
                Description = operation.Description,
                IsVerified = true,
            })
            .ToList();

    /// <summary>
    /// Gets the model-facing function names of both tools.
    /// </summary>
    public static IEnumerable<string> GetFunctionNames()
        => OutlookOperations.Select(operation => $"{OutlookToolName}_{operation.Id}")
            .Concat(SharePointOperations.Select(operation => $"{SharePointToolName}_{operation.Id}"));

    /// <summary>
    /// Returns the Microsoft 365 tool entries saved on any node's tools config.
    /// </summary>
    public static List<M365AgentToolEntry> CollectEntries(ReactFlowDataModel? flow)
    {
        var entries = new List<M365AgentToolEntry>();
        foreach (var node in flow?.Nodes ?? [])
        {
            foreach (var input in node?.Data?.Inputs ?? [])
            {
                if (!ResourceFlowAccessHelpers.IsToolsConfigKey(input.Key) ||
                    ResourceFlowAccessHelpers.IsEmptyInputValue(input.Value) ||
                    !ResourceFlowAccessHelpers.TryGetToolsArray(System.Text.Json.JsonSerializer.SerializeToNode(input.Value), out var tools) ||
                    tools is null)
                {
                    continue;
                }

                foreach (var tool in tools.OfType<JsonObject>())
                {
                    var toolName = tool["tool"]?.ToString();
                    var credentialName = CredentialReferenceUtil.Resolve(tool);
                    if (!IsAgentToolName(toolName) || credentialName is null)
                    {
                        continue;
                    }

                    var actions = (tool["actions"] as JsonArray)?.OfType<JsonObject>()
                        .Select(action => action["action"]?.ToString() ?? string.Empty)
                        .Where(action => action.Length > 0) ?? [];
                    var addresses = (tool["addresses"] as JsonArray)?
                        .Select(address => address?.ToString().Trim() ?? string.Empty)
                        .Where(address => address.Length > 0)
                        .ToList() ?? [];

                    entries.Add(new M365AgentToolEntry(
                        toolName!.Trim().ToLowerInvariant(),
                        credentialName,
                        actions.ToHashSet(StringComparer.OrdinalIgnoreCase),
                        addresses));
                }
            }
        }

        return entries;
    }

    /// <summary>
    /// Returns whether the agent may use the credential for a caller who has no access to it. Only a
    /// published agent named on a restricted credential may; an open credential lends nothing.
    /// </summary>
    public static bool IsLentToAgent(bool isPublished, ConfigureEnvironmentType envType, bool isRestricted, bool isListedAgent)
        => isPublished && envType == ConfigureEnvironmentType.Prod && isRestricted && isListedAgent;

    /// <summary>
    /// Returns the saved address the requested one refers to. An empty request means the only saved address.
    /// </summary>
    public static string? MatchAddress(IReadOnlyList<string> saved, string? requested)
    {
        if (string.IsNullOrWhiteSpace(requested))
        {
            return saved.Distinct(StringComparer.OrdinalIgnoreCase).Count() == 1 ? saved[0] : null;
        }

        var wanted = requested.Trim().TrimEnd('/');
        return saved.FirstOrDefault(address => string.Equals(address.TrimEnd('/'), wanted, StringComparison.OrdinalIgnoreCase));
    }

    /// <summary>
    /// Reads a model argument as trimmed text, or empty when it is absent.
    /// </summary>
    public static string ReadText(IReadOnlyDictionary<string, JsonElement> arguments, string name)
        => arguments.TryGetValue(name, out var value) && value.ValueKind is not (JsonValueKind.Null or JsonValueKind.Undefined)
            ? (value.ValueKind == JsonValueKind.String ? value.GetString()! : value.GetRawText()).Trim()
            : string.Empty;

    /// <summary>
    /// Reads a model argument that the action cannot run without.
    /// </summary>
    public static string RequireText(IReadOnlyDictionary<string, JsonElement> arguments, string name)
        => ReadText(arguments, name) is { Length: > 0 } value
            ? value
            : throw new M365AgentToolException($"'{name}' is required.");
}
