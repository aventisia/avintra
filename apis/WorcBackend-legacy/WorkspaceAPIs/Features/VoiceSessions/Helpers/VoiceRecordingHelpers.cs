namespace WorkspaceAPIs.Features.VoiceSessions.Helpers;

/// <summary>
/// Shared storage names for voice call recordings written by the LiveKit egress service.
/// </summary>
public static class VoiceRecordingHelpers
{
    /// <summary>The private Azure Blob container that holds every call recording.</summary>
    public const string ContainerName = "voice-recordings";

    /// <summary>
    /// Returns the blob name for one conversation's recording; the worker writes the same path.
    /// </summary>
    /// <param name="tenantId">The tenant that owns the conversation.</param>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <returns>A tenant-prefixed OGG blob name.</returns>
    public static string BlobName(Guid tenantId, Guid conversationId) =>
        $"{tenantId}/{conversationId}.ogg";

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
