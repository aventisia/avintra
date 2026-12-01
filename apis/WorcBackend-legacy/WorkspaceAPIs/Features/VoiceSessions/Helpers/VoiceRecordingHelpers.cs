using System.Globalization;

namespace WorkspaceAPIs.Features.VoiceSessions.Helpers;

/// <summary>
/// Shared storage names for voice call recordings written by the LiveKit egress service.
/// </summary>
public static class VoiceRecordingHelpers
{
    /// <summary>The shared container that holds recordings written before tenants had private containers.</summary>
    public const string LegacyContainerName = "voice-recordings";

    /// <summary>Status value for a recording that does not need redaction.</summary>
    public const string RecordingStatusNotRequired = "not_required";

    /// <summary>Status value for a recording that is being processed.</summary>
    public const string RecordingStatusProcessing = "processing";

    /// <summary>Status value for a recording whose redaction completed.</summary>
    public const string RecordingStatusRedacted = "redacted";

    /// <summary>Status value for a recording whose redaction failed.</summary>
    public const string RecordingStatusFailed = "failed";

    /// <summary>
    /// Reads the tenant's blob container from the tenant entity, or null when it has none.
    /// </summary>
    /// <param name="tenantDbContext">The tenant database context to read with.</param>
    /// <param name="tenantId">The tenant that owns the conversation.</param>
    /// <param name="cancellationToken">Cancels the database read.</param>
    /// <returns>The tenant's container name, or null when the tenant is missing or unprovisioned.</returns>
    public static async Task<string?> GetTenantContainerNameAsync(
        TenantDbContext tenantDbContext,
        Guid tenantId,
        CancellationToken cancellationToken = default)
    {
        var containerName = await tenantDbContext.ReadOnlyTenants
            .Where(tenant => tenant.Id == tenantId)
            .Select(tenant => tenant.ContainerName)
            .SingleOrDefaultAsync(cancellationToken);

        return string.IsNullOrWhiteSpace(containerName) ? null : containerName;
    }

    /// <summary>
    /// Returns the blob name for one conversation's recording; the worker writes the same path.
    /// </summary>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <returns>A recording OGG blob name inside the tenant's container.</returns>
    public static string BlobName(Guid conversationId) =>
        $"recordings/{conversationId}.ogg";

    /// <summary>
    /// Returns the blob name for one conversation's recording-status sidecar.
    /// </summary>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <returns>A recording status blob name inside the tenant's container.</returns>
    public static string StatusBlobName(Guid conversationId) =>
        $"recordings/{conversationId}.status.json";

    /// <summary>
    /// Reads the recording redaction status and the time audio started, or nulls when no sidecar exists.
    /// </summary>
    /// <param name="blobStorage">The storage client to read with.</param>
    /// <param name="containerName">The tenant's blob container, or null when it is unknown.</param>
    /// <param name="tenantId">The tenant that owns the conversation.</param>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <param name="cancellationToken">Cancels the blob reads.</param>
    /// <returns>The sidecar values, or nulls when the sidecar is absent or unreadable.</returns>
    public static async Task<(string? Status, DateTimeOffset? StartedAt)> ReadRecordingMetadataAsync(
        IAzureBlobStorageService blobStorage,
        string? containerName,
        Guid tenantId,
        Guid conversationId,
        CancellationToken cancellationToken = default)
    {
        if (containerName is not null)
        {
            var metadata = await TryReadSidecarAsync(
                blobStorage,
                containerName,
                StatusBlobName(conversationId),
                cancellationToken);
            if (metadata is not null)
                return metadata.Value;
        }

        var legacyMetadata = await TryReadSidecarAsync(
            blobStorage,
            LegacyContainerName,
            LegacyStatusBlobName(tenantId, conversationId),
            cancellationToken);
        return legacyMetadata ?? ((string?)null, (DateTimeOffset?)null);
    }

    /// <summary>
    /// Deletes one conversation's recording and status sidecar; returns false when a blob cannot be removed.
    /// </summary>
    /// <param name="blobStorage">The storage client to delete with.</param>
    /// <param name="containerName">The tenant's blob container, or null when it is unknown.</param>
    /// <param name="tenantId">The tenant that owns the conversation.</param>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <returns>True when no recording remains; otherwise, false.</returns>
    public static async Task<bool> TryDeleteRecordingAsync(
        IAzureBlobStorageService blobStorage,
        string? containerName,
        Guid tenantId,
        Guid conversationId)
    {
        try
        {
            await DeleteBlobAsync(blobStorage, LegacyContainerName, LegacyBlobName(tenantId, conversationId));
            await DeleteBlobAsync(blobStorage, LegacyContainerName, LegacyStatusBlobName(tenantId, conversationId));
            if (containerName is not null)
            {
                await DeleteBlobAsync(blobStorage, containerName, BlobName(conversationId));
                await DeleteBlobAsync(blobStorage, containerName, StatusBlobName(conversationId));
            }

            return true;
        }
        catch (Exception)
        {
            return false;
        }
    }

    /// <summary>
    /// Finds one conversation's recording in the tenant container, then in the legacy shared container.
    /// </summary>
    /// <param name="blobStorage">The storage client to read with.</param>
    /// <param name="containerName">The tenant's blob container, or null when it is unknown.</param>
    /// <param name="tenantId">The tenant that owns the conversation.</param>
    /// <param name="conversationId">The voice conversation identifier.</param>
    /// <returns>The blob's container and name, or null when the recording is absent.</returns>
    public static async Task<(string ContainerName, string BlobName)?> FindRecordingAsync(
        IAzureBlobStorageService blobStorage,
        string? containerName,
        Guid tenantId,
        Guid conversationId)
    {
        if (containerName is not null)
        {
            var blobName = BlobName(conversationId);
            if (await blobStorage.FileExistsAsync(containerName, blobName))
                return (containerName, blobName);
        }

        var legacyBlobName = LegacyBlobName(tenantId, conversationId);
        return await blobStorage.FileExistsAsync(LegacyContainerName, legacyBlobName)
            ? (LegacyContainerName, legacyBlobName)
            : null;
    }

    private static string LegacyBlobName(Guid tenantId, Guid conversationId) =>
        $"{tenantId}/{conversationId}.ogg";

    private static string LegacyStatusBlobName(Guid tenantId, Guid conversationId) =>
        $"{tenantId}/{conversationId}.status.json";

    private static async Task<(string? Status, DateTimeOffset? StartedAt)?> TryReadSidecarAsync(
        IAzureBlobStorageService blobStorage,
        string containerName,
        string statusName,
        CancellationToken cancellationToken)
    {
        if (!await blobStorage.FileExistsAsync(containerName, statusName))
            return null;

        try
        {
            var file = await blobStorage.DownloadFileAsync(containerName, statusName);
            await using var stream = file.Content;
            using var document = await JsonDocument.ParseAsync(stream, cancellationToken: cancellationToken);
            var root = document.RootElement;

            var status = root.TryGetProperty("status", out var statusValue)
                && statusValue.ValueKind == JsonValueKind.String
                ? statusValue.GetString()
                : null;
            DateTimeOffset? startedAt = null;
            if (root.TryGetProperty("startedAt", out var startedAtValue)
                && startedAtValue.ValueKind == JsonValueKind.String
                && DateTimeOffset.TryParse(
                    startedAtValue.GetString(),
                    CultureInfo.InvariantCulture,
                    DateTimeStyles.RoundtripKind,
                    out var parsed))
            {
                startedAt = parsed;
            }

            return (status, startedAt);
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

    private static async Task DeleteBlobAsync(
        IAzureBlobStorageService blobStorage,
        string containerName,
        string blobName)
    {
        if (await blobStorage.FileExistsAsync(containerName, blobName))
            await blobStorage.DeleteFileAsync(containerName, blobName);
    }
}
