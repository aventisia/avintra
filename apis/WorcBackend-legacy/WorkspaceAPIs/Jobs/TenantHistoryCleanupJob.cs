using WorkspaceAPIs.Features.VoiceSessions.Helpers;

namespace WorkspaceAPIs.Jobs
{
    /// <summary>
    /// A job that handles the cleanup of tenant history records based on a retention policy.
    /// It fetches tenant subscription data from an external API and processes the cleanup.
    /// </summary>
    public class TenantHistoryCleanupJob : IJob
    {
        private readonly WorkspaceInternalDbContext _workspaceInternalDbContext;
        private readonly WorkspaceDbContext _workspaceDbContext;
        private readonly TenantDbContext _tenantDbContext;
        private readonly IServiceProvider _serviceProvider;
        private readonly ILogger<TenantHistoryCleanupJob> _logger;

        public TenantHistoryCleanupJob(
            WorkspaceInternalDbContext workspaceInternalDbContext,
            WorkspaceDbContext workspaceDbContext,
            TenantDbContext tenantDbContext,
            IServiceProvider serviceProvider,
            ILogger<TenantHistoryCleanupJob> logger)
        {
            _workspaceInternalDbContext = workspaceInternalDbContext;
            _workspaceDbContext = workspaceDbContext;
            _tenantDbContext = tenantDbContext;
            _serviceProvider = serviceProvider;
            _logger = logger;
        }

        // The main method that Quartz calls to execute the job. It processes tenant history cleanup.
        public async Task Execute(IJobExecutionContext context)
        {
            var currentDateTime = DateTimeOffset.UtcNow;

            try
            {
                // Call external API to get tenant subscription information
                HttpResponseMessage httpResponse = await RequestExternalAPIUtil.RequestExternalAPI(
                    CrudTypesEnum.Read,
                    "http://localhost:4000/api/tenant-subscriptions/retention",
                    null,
                    null
                );

                // Handle failed external API call
                if (!httpResponse.IsSuccessStatusCode)
                {
                    _logger.LogError("External API call failed. Status Code: {StatusCode}, Reason: {ReasonPhrase}",
                        httpResponse.StatusCode,
                        httpResponse.ReasonPhrase
                    );

                    return;
                }

                // Parse the response content
                var responseContent = await httpResponse.Content.ReadAsStringAsync();

                // Deserialize the response into tenant subscription data
                var tenantSubscriptions = JsonConvert.DeserializeObject<ServiceResponse<List<TenantSubscriptionInfoDto>>>(
                    responseContent,
                    new JsonSerializerSettings
                    {
                        MissingMemberHandling = MissingMemberHandling.Ignore,
                        ContractResolver = new Newtonsoft.Json.Serialization.CamelCasePropertyNamesContractResolver()
                    }
                );

                // Validate the external service response
                if (tenantSubscriptions?.StatusCode != 200 || tenantSubscriptions?.Data == null)
                {
                    _logger.LogError("Failed to deserialize the external API response or no valid data found.");
                    return; // Exit early if the data is not valid or missing
                }

                // Process each tenant's subscription and cleanup their history records
                foreach (var tenantSubscription in tenantSubscriptions.Data)
                {
                    // IMPORTANT NOTE: the purge follows the stored retention, never the Community cap, so
                    // a paid database booted as Community cannot lose history; the cap is enforced on reads.
                    var historyRetentionDays = HistoryRetentionUtil.GetStoredRetentionDays(tenantSubscription.HistoryRetentionDays);

                    // IMPORTANT NOTE: an unlimited plan stores int.MaxValue, which overflows AddDays;
                    // unlimited retention means "no cleanup", never a purge.
                    if (historyRetentionDays == int.MaxValue)
                    {
                        continue;
                    }

                    var retentionDate = currentDateTime.AddDays(-historyRetentionDays).Date;

                    // Retrieve tenant history records older than the retention date
                    var jobs = await _workspaceInternalDbContext.Jobs
                        .Where(w => w.TenantId == tenantSubscription.TenantId && w.CreatedOn.Date <= retentionDate)
                        .ToListAsync();

                    // If old records are found, delete them
                    if (jobs.Any())
                    {
                        _workspaceInternalDbContext.Jobs.RemoveRange(jobs);
                        await _workspaceInternalDbContext.SaveChangesAsync();
                    }

                    await PurgeVoiceConversationsAsync(tenantSubscription.TenantId, retentionDate);
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "An error occurred while processing the tenant history retention job.");
            }
        }

        private async Task PurgeVoiceConversationsAsync(Guid tenantId, DateTime cutoff)
        {
            var containerName = await VoiceRecordingHelpers.GetTenantContainerNameAsync(
                _tenantDbContext,
                tenantId);
            // IMPORTANT NOTE: an unprovisioned tenant still has recordings in the legacy shared
            // container, so the batch must keep purging rather than accumulate history forever.
            if (containerName is null)
            {
                _logger.LogWarning(
                    "Voice recording container is unknown for tenant {TenantId}; purging the legacy shared container only.",
                    tenantId);
            }

            var retentionEnd = cutoff.AddDays(1);
            while (true)
            {
                var conversationIds = await _workspaceDbContext.Conversations
                    .IgnoreQueryFilters()
                    .Where(conversation =>
                        conversation.TenantId == tenantId &&
                        conversation.Channel == ConversationChannelEnum.Voice &&
                        conversation.CreatedOn < retentionEnd)
                    .OrderBy(conversation => conversation.Id)
                    .Select(conversation => conversation.Id)
                    .Take(1000)
                    .ToListAsync();

                if (conversationIds.Count == 0)
                    return;

                if (!await DeleteRecordingsAsync(tenantId, containerName, conversationIds))
                    return;

                await using var transaction = await _workspaceDbContext.Database.BeginTransactionAsync();

                await _workspaceDbContext.ConversationMessages
                    .IgnoreQueryFilters()
                    .Where(message => conversationIds.Contains(message.ConversationId))
                    .ExecuteDeleteAsync();

                await _workspaceDbContext.Conversations
                    .IgnoreQueryFilters()
                    .Where(conversation => conversationIds.Contains(conversation.Id))
                    .ExecuteDeleteAsync();

                await transaction.CommitAsync();
            }
        }

        // IMPORTANT NOTE: fail-closed — false keeps the batch for the next run, so PII blobs are never orphaned by retention
        private async Task<bool> DeleteRecordingsAsync(
            Guid tenantId,
            string? containerName,
            IReadOnlyCollection<Guid> conversationIds)
        {
            IAzureBlobStorageService blobStorage;
            try
            {
                // IMPORTANT NOTE: the storage client is resolved lazily because its
                // constructor throws when no Azure connection string is configured.
                blobStorage = _serviceProvider.GetRequiredService<IAzureBlobStorageService>();
            }
            catch (Exception exception)
            {
                _logger.LogWarning(
                    exception,
                    "Voice recording storage is unavailable; skipping the recording purge for tenant {TenantId}.",
                    tenantId);
                return false;
            }

            foreach (var conversationId in conversationIds)
            {
                if (!await VoiceRecordingHelpers.TryDeleteRecordingAsync(
                    blobStorage,
                    containerName,
                    tenantId,
                    conversationId))
                {
                    _logger.LogError(
                        "Failed to delete the voice recording. TenantId: {TenantId}, ConversationId: {ConversationId}",
                        tenantId,
                        conversationId);
                    return false;
                }
            }

            return true;
        }
    }
}
