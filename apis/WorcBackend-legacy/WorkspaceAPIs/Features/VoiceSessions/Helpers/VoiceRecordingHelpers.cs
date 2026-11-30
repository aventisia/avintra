namespace WorkspaceAPIs.Features.VoiceSessions.Helpers;

/// <summary>
/// Shared storage names for voice call recordings written by the LiveKit egress service.
/// </summary>
public static class VoiceRecordingHelpers
{
    /// <summary>The private Azure Blob container that holds every call recording.</summary>
    public const string ContainerName = "voice-recordings";

    /// <summary>Status value for a recording that does not need redaction.</summary>
    public const string RecordingStatusNotRequired = "not_required";

    /// <summary>Status value for a recording that is being processed.</summary>
    public const string RecordingStatusProcessing = "processing";

    /// <summary>Status value for a recording whose redaction completed.</summary>
    public const string RecordingStatusRedacted = "redacted";

    /// <summary>Status value for a recording whose redaction failed.</summary>
    public const string RecordingStatusFailed = "failed";

    /// <summary>
    /// Returns the blob name for one conversation's recording; the worker writes the same path.
    /// </summary>
    /// <param name="tenantId">The tenant that owns the conversation.</param>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <returns>A tenant-prefixed OGG blob name.</returns>
    public static string BlobName(Guid tenantId, Guid conversationId) =>
        $"{tenantId}/{conversationId}.ogg";

    /// <summary>
    /// Returns the blob name for one conversation's recording-status sidecar.
    /// </summary>
    /// <param name="tenantId">The tenant that owns the conversation.</param>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <returns>A tenant-prefixed status blob name.</returns>
    public static string StatusBlobName(Guid tenantId, Guid conversationId) =>
        $"{tenantId}/{conversationId}.status.json";

    /// <summary>
    /// Reads the recording redaction status, or null when no sidecar exists.
    /// </summary>
    /// <param name="blobStorage">The storage client to read with.</param>
    /// <param name="tenantId">The tenant that owns the conversation.</param>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <returns>The status name, or null when the sidecar is absent.</returns>
    public static async Task<string?> TryReadRecordingStatusAsync(
        IAzureBlobStorageService blobStorage,
        Guid tenantId,
        Guid conversationId)
    {
        var statusName = StatusBlobName(tenantId, conversationId);
        if (!await blobStorage.FileExistsAsync(ContainerName, statusName))
            return null;

        try
        {
            var file = await blobStorage.DownloadFileAsync(ContainerName, statusName);
            await using var stream = file.Content;
            using var document = await JsonDocument.ParseAsync(stream);
            return document.RootElement.TryGetProperty("status", out var status)
                ? status.GetString()
                : null;
        }
        catch (FileNotFoundException)
        {
            return null;
        }
        catch (System.Text.Json.JsonException)
        {
            return null;
        }
    }

    /// <summary>
    /// Deletes one conversation's recording; returns false when the blob cannot be removed.
    /// </summary>
    /// <param name="blobStorage">The storage client to delete with.</param>
    /// <param name="tenantId">The tenant that owns the conversation.</param>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <returns>True when no recording remains; otherwise, false.</returns>
    public static async Task<bool> TryDeleteRecordingAsync(
        IAzureBlobStorageService blobStorage,
        Guid tenantId,
        Guid conversationId)
    {
        try
        {
            var blobName = BlobName(tenantId, conversationId);
            if (await blobStorage.FileExistsAsync(ContainerName, blobName))
                await blobStorage.DeleteFileAsync(ContainerName, blobName);
            return true;
        }
        catch (Exception)
        {
            return false;
        }
    }
}
