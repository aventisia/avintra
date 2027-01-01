using WorkspaceAPIs.Features.CloudConnectors.M365.Outlook.Helpers;

namespace WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;

/// <summary>
/// Runs the SharePoint tool actions on the Documents library of one chosen site.
/// </summary>
internal sealed class M365SharePointAgentActions(string graphBaseUrl, string accessToken)
{
    private const string ItemFields = "$select=id,name,size,webUrl,createdDateTime,lastModifiedDateTime,file,folder";

    private sealed record DriveItem(string DriveId, string Id, string Name, long Size, string? WebUrl, bool IsFile, bool IsFolder);

    public async Task<JsonDocument> RunAsync(
        string action,
        string siteAddress,
        string? destinationAddress,
        IReadOnlyDictionary<string, JsonElement> arguments)
    {
        var siteUrl = $"{graphBaseUrl}/{M365SharePointAgentToolHelpers.SiteResource(siteAddress)}";
        var name = action.ToLowerInvariant();
        if (name == "get_site_by_path")
        {
            return await SendAsync(HttpClientHelper.GetAsync(siteUrl, accessToken));
        }

        var driveId = await GetDriveIdAsync(siteAddress);
        switch (name)
        {
            case "list_files_and_folders":
                {
                    var folder = M365SharePointAgentToolHelpers.EscapeDrivePath(M365AgentToolHelpers.ReadText(arguments, "folder_path"));
                    var children = folder.Length == 0 ? "root/children" : $"root:/{folder}:/children";
                    return await SendAsync(HttpClientHelper.GetAsync(
                        $"{graphBaseUrl}/drives/{driveId}/{children}?$top=200&{ItemFields}", accessToken));
                }
            case "get_file_by_path":
                {
                    var item = await GetItemAsync(driveId, M365AgentToolHelpers.RequireText(arguments, "path"));
                    return await SendAsync(HttpClientHelper.GetAsync($"{ItemUrl(item)}?{ItemFields}", accessToken));
                }
            case "download_file":
                return await DownloadAsync(await GetFileAsync(driveId, arguments));
            case "upload_file":
                return await UploadAsync(driveId, arguments);
            case "update_file_properties":
                {
                    var newName = M365SharePointAgentToolHelpers.ValidateName(M365AgentToolHelpers.RequireText(arguments, "new_name"));
                    var file = await GetFileAsync(driveId, arguments);
                    return await SendAsync(HttpClientHelper.PatchAsync(ItemUrl(file), new { name = newName }, accessToken));
                }
            case "copy_file":
            case "move_file":
                return await TransferAsync(name == "copy_file", driveId, destinationAddress ?? siteAddress, arguments);
            case "delete_file":
                return await SendAsync(HttpClientHelper.DeleteAsync(ItemUrl(await GetFileAsync(driveId, arguments)), accessToken));
            case "check_out_file":
                return await SendAsync(HttpClientHelper.PostAsync(
                    $"{ItemUrl(await GetFileAsync(driveId, arguments))}/checkout", (object)null!, accessToken));
            case "check_in_file":
                {
                    var body = new Dictionary<string, object>
                    {
                        ["comment"] = M365AgentToolHelpers.ReadText(arguments, "comment"),
                    };
                    if (M365AgentToolHelpers.ReadText(arguments, "major_version") == "true")
                    {
                        body["checkInAs"] = "published";
                    }

                    return await SendAsync(HttpClientHelper.PostAsync(
                        $"{ItemUrl(await GetFileAsync(driveId, arguments))}/checkin", body, accessToken));
                }
            case "get_file_versions":
                return await SendAsync(HttpClientHelper.GetAsync(
                    $"{ItemUrl(await GetFileAsync(driveId, arguments))}/versions", accessToken));
            default:
                throw new M365AgentToolException($"Unknown SharePoint action '{action}'.");
        }
    }

    private async Task<JsonDocument> DownloadAsync(DriveItem file)
    {
        if (!M365SharePointAgentToolHelpers.IsReadableFile(file.Name))
        {
            throw new M365AgentToolException($"'{file.Name}' cannot be read. Only PDF, Word, Excel, CSV and text files can.");
        }

        if (file.Size > M365SharePointAgentToolHelpers.MaxDownloadBytes)
        {
            throw new M365AgentToolException($"'{file.Name}' is too large to read. The limit is 10 MB.");
        }

        var bytes = await HttpClientHelper.GetByteArrayAsync($"{ItemUrl(file)}/content", accessToken)
            ?? throw new M365AgentToolException($"'{file.Name}' could not be downloaded.");

        return System.Text.Json.JsonSerializer.SerializeToDocument(new
        {
            name = file.Name,
            size = file.Size,
            webUrl = file.WebUrl,
            base64 = Convert.ToBase64String(bytes),
        });
    }

    private async Task<JsonDocument> UploadAsync(string driveId, IReadOnlyDictionary<string, JsonElement> arguments)
    {
        var folder = M365SharePointAgentToolHelpers.EscapeDrivePath(M365AgentToolHelpers.ReadText(arguments, "folder_path"));
        var fileName = M365AgentToolHelpers.RequireText(arguments, "file_name");
        var escapedName = M365SharePointAgentToolHelpers.EscapeName(fileName);
        if (!M365SharePointAgentToolHelpers.IsTextFile(fileName))
        {
            throw new M365AgentToolException($"Only text files can be written, not '{fileName}'.");
        }

        var content = arguments.TryGetValue("content", out var value) && value.ValueKind == JsonValueKind.String
            ? Encoding.UTF8.GetBytes(value.GetString()!)
            : throw new M365AgentToolException("'content' is required.");
        if (content.Length > M365SharePointAgentToolHelpers.MaxUploadBytes)
        {
            throw new M365AgentToolException("The content is too large to upload. The limit is 4 MB.");
        }

        var target = folder.Length == 0 ? escapedName : $"{folder}/{escapedName}";
        return await SendAsync(HttpClientHelper.PutAsync(
            $"{graphBaseUrl}/drives/{driveId}/root:/{target}:/content", content, accessToken, mediaType: "text/plain"));
    }

    private async Task<JsonDocument> TransferAsync(
        bool isCopy,
        string sourceDriveId,
        string destinationAddress,
        IReadOnlyDictionary<string, JsonElement> arguments)
    {
        var newName = M365AgentToolHelpers.ReadText(arguments, "new_name");
        if (newName.Length > 0)
        {
            M365SharePointAgentToolHelpers.ValidateName(newName);
        }

        var file = await GetFileAsync(sourceDriveId, arguments);
        var folder = await GetItemAsync(
            await GetDriveIdAsync(destinationAddress),
            M365AgentToolHelpers.ReadText(arguments, "destination_folder_path"));
        if (!folder.IsFolder)
        {
            throw new M365AgentToolException($"'{folder.Name}' is not a folder.");
        }

        var body = new Dictionary<string, object>
        {
            ["parentReference"] = new Dictionary<string, object> { ["driveId"] = folder.DriveId, ["id"] = folder.Id },
        };
        if (newName.Length > 0)
        {
            body["name"] = newName;
        }

        return await SendAsync(isCopy
            ? HttpClientHelper.PostAsync($"{ItemUrl(file)}/copy?@microsoft.graph.conflictBehavior=rename", body, accessToken)
            : HttpClientHelper.PatchAsync(ItemUrl(file), body, accessToken));
    }

    private async Task<string> GetDriveIdAsync(string siteAddress)
    {
        using var site = await SendAsync(HttpClientHelper.GetAsync(
            $"{graphBaseUrl}/{M365SharePointAgentToolHelpers.SiteResource(siteAddress)}", accessToken));
        using var drive = await SendAsync(HttpClientHelper.GetAsync(
            $"{graphBaseUrl}/sites/{site.RootElement.GetProperty("id").GetString()}/drive", accessToken));
        return drive.RootElement.GetProperty("id").GetString()!;
    }

    private async Task<DriveItem> GetItemAsync(string driveId, string path)
    {
        var escaped = M365SharePointAgentToolHelpers.EscapeDrivePath(path);
        var resource = escaped.Length == 0 ? "root" : $"root:/{escaped}";
        using var document = await SendAsync(HttpClientHelper.GetAsync(
            $"{graphBaseUrl}/drives/{driveId}/{resource}?{ItemFields}", accessToken));
        var item = document.RootElement;
        return new DriveItem(
            driveId,
            item.GetProperty("id").GetString()!,
            item.GetProperty("name").GetString()!,
            item.TryGetProperty("size", out var size) ? size.GetInt64() : 0,
            item.TryGetProperty("webUrl", out var webUrl) ? webUrl.GetString() : null,
            item.TryGetProperty("file", out _),
            item.TryGetProperty("folder", out _) || escaped.Length == 0);
    }

    private async Task<DriveItem> GetFileAsync(string driveId, IReadOnlyDictionary<string, JsonElement> arguments)
    {
        var item = await GetItemAsync(driveId, M365AgentToolHelpers.RequireText(arguments, "path"));
        return item.IsFile
            ? item
            : throw new M365AgentToolException($"'{item.Name}' is not a file.");
    }

    private string ItemUrl(DriveItem item) => $"{graphBaseUrl}/drives/{item.DriveId}/items/{item.Id}";

    private static async Task<JsonDocument> SendAsync(Task<JsonDocument?> request)
    {
        var result = await request ?? throw new M365AgentToolException("SharePoint did not answer.");
        if (OutlookAttachmentHelpers.TryGetGraphFailure(result, out var error))
        {
            throw new M365AgentToolException(
                $"SharePoint refused the request: {(error?.Length > 300 ? error[..300] : error)}");
        }

        return result;
    }
}
