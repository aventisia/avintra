namespace WorkspaceAPIs.Services;

public class TenantPurgeService : ITenantPurgeService
{
    private const string LlmPipelineClientName = "LLMPipeline";
    private static readonly TimeSpan ExternalPurgeTimeout = TimeSpan.FromSeconds(30);

    private readonly WorkspaceDbContext _workspaceDbContext;
    private readonly ICorsairSidecarService _corsairSidecarService;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ILogger<TenantPurgeService> _logger;

    public TenantPurgeService(
        WorkspaceDbContext workspaceDbContext,
        ICorsairSidecarService corsairSidecarService,
        IHttpClientFactory httpClientFactory,
        EnvironmentConfig environmentConfig,
        ILogger<TenantPurgeService> logger)
    {
        _workspaceDbContext = workspaceDbContext;
        _corsairSidecarService = corsairSidecarService;
        _httpClientFactory = httpClientFactory;
        _environmentConfig = environmentConfig;
        _logger = logger;
    }

    public async Task<ServiceResponse<bool>> PurgeTenantAsync(Guid tenantId, Guid? actingUserId = null)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to purge tenant data", 500);

        try
        {
            if (!await PurgeCorsairCredentialsAsync(tenantId))
                return serviceResponse.Update("Failed to purge tenant credentials", 500);

            if (!await PurgeVectorIndexAsync(tenantId))
                return serviceResponse.Update("Failed to purge tenant vectors", 500);

            await PurgeWorkspaceDataAsync(tenantId, actingUserId);

            return serviceResponse.Update("Tenant data purged", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to purge Workspace data for tenant {TenantId}.", tenantId);
            return serviceResponse;
        }
    }

    private async Task<bool> PurgeCorsairCredentialsAsync(Guid tenantId)
    {
        var credentials = await _workspaceDbContext.VaultCredentials
            .IgnoreQueryFilters()
            .Where(v => v.TenantId == tenantId)
            .Select(v => new { v.Id, v.Type, v.Scope })
            .ToListAsync();

        foreach (var credential in credentials)
        {
            var isPersonal = credential.Scope == VaultCredentialScopeEnum.User;
            if (!await _corsairSidecarService.UnmirrorVaultCredentialAsync(credential.Id, credential.Type, isPersonal))
            {
                _logger.LogError(
                    "Failed to remove mirrored Corsair credential {VaultCredentialId} for tenant {TenantId}.",
                    credential.Id,
                    tenantId);
                return false;
            }
        }

        return true;
    }

    private async Task<bool> PurgeVectorIndexAsync(Guid tenantId)
    {
        var llmPipelineBaseUrl = _environmentConfig.LlmPipelineApiBaseUrl?.TrimEnd('/');
        if (string.IsNullOrWhiteSpace(llmPipelineBaseUrl))
        {
            _logger.LogError("LLMPipeline Qdrant purge failed for tenant {TenantId}: LLMPipelineApiBaseUrl is not configured.", tenantId);
            return false;
        }

        using var request = new HttpRequestMessage(HttpMethod.Delete, $"{llmPipelineBaseUrl}/api/internal/tenant");
        request.Headers.Authorization = new AuthenticationHeaderValue(
            "Bearer",
            TenantPurgeTokenUtil.CreateToken(_environmentConfig, tenantId));
        request.Content = new StringContent(
            System.Text.Json.JsonSerializer.Serialize(new { tenantId }),
            Encoding.UTF8,
            MediaTypeHeaderValue.Parse("application/json"));

        var client = _httpClientFactory.CreateClient(LlmPipelineClientName);
        using var timeout = new CancellationTokenSource(ExternalPurgeTimeout);
        using var response = await client.SendAsync(request, timeout.Token);
        if (!response.IsSuccessStatusCode)
        {
            var content = await response.Content.ReadAsStringAsync();
            _logger.LogError(
                "LLMPipeline Qdrant purge returned {StatusCode} for tenant {TenantId}: {Content}",
                (int)response.StatusCode,
                tenantId,
                content);
            return false;
        }

        try
        {
            var purgeResult = await response.Content.ReadFromJsonAsync<TenantPurgeResponseDto>();
            if (purgeResult == null
                || purgeResult.TenantId != tenantId
                || purgeResult.CollectionsCleared < 0)
            {
                _logger.LogError("LLMPipeline Qdrant purge returned an invalid response for tenant {TenantId}.", tenantId);
                return false;
            }
        }
        catch (System.Text.Json.JsonException ex)
        {
            _logger.LogError(ex, "LLMPipeline Qdrant purge returned an unreadable response for tenant {TenantId}.", tenantId);
            return false;
        }

        return true;
    }

    private async Task PurgeWorkspaceDataAsync(Guid tenantId, Guid? actingUserId)
    {
        await using var transaction = await _workspaceDbContext.Database.BeginTransactionAsync();

        await _workspaceDbContext.Set<ChatArtifact>()
            .IgnoreQueryFilters()
            .Where(e => e.TenantId == tenantId)
            .ExecuteUpdateAsync(s => s.SetProperty(e => e.PreviousVersionId, (Guid?)null));

        await DeleteTenantRowsAsync<QueueTransactionEvent>(tenantId);
        await DeleteTenantRowsAsync<JobNodeExecutionLog>(tenantId);
        await DeleteTenantRowsAsync<ConnectorConnectAttempt>(tenantId);
        await DeleteTenantRowsAsync<User_Tool>(tenantId);
        await DeleteTenantRowsAsync<TenantPlatformTool>(tenantId);
        await DeleteTenantRowsAsync<TenantSkill>(tenantId);
        await DeleteTenantRowsAsync<FlowUser>(tenantId);
        await DeleteTenantRowsAsync<QueueUser>(tenantId);
        await DeleteTenantRowsAsync<ResourceFlowAccess>(tenantId);
        await DeleteTenantRowsAsync<ResourceUserAccess>(tenantId);
        await DeleteTenantRowsAsync<NotificationUser>(tenantId);
        await DeleteTenantRowsAsync<Notification>(tenantId);
        await DeleteTenantRowsAsync<TriggerFlowVersion>(tenantId);
        await DeleteTenantRowsAsync<Machine_FlowVersion>(tenantId);
        await DeleteTenantRowsAsync<TicketComment>(tenantId);
        await DeleteTenantRowsAsync<TicketAttachment>(tenantId);
        await DeleteTenantRowsAsync<TicketHistory>(tenantId);
        await DeleteTenantRowsAsync<Ticket>(tenantId);
        await DeleteTenantRowsAsync<TemplateResource>(tenantId);
        await DeleteTenantRowsAsync<KnowledgeBaseFile>(tenantId);
        await DeleteTenantRowsAsync<SkillFile>(tenantId);
        await DeleteTenantRowsAsync<SkillVersion>(tenantId);
        await DeleteTenantRowsAsync<TelephonyMenuOption>(tenantId);
        await DeleteTenantRowsAsync<TelephonyPhoneNumber>(tenantId);
        await DeleteTenantRowsAsync<ChatProjectFile>(tenantId);
        await DeleteTenantRowsAsync<ChatAutomation>(tenantId);
        await DeleteTenantRowsAsync<ChatArtifact>(tenantId);
        await DeleteTenantRowsAsync<ConversationMessage>(tenantId);
        await DeleteTenantRowsAsync<Conversation>(tenantId);
        await DeleteTenantRowsAsync<ChatProject>(tenantId);
        await DeleteTenantRowsAsync<Job>(tenantId);
        await DeleteTenantRowsAsync<QueueTransaction>(tenantId);
        await DeleteTenantRowsAsync<Queue>(tenantId);
        await DeleteTenantRowsAsync<Trigger>(tenantId);
        await DeleteTenantRowsAsync<FlowVersionHistory>(tenantId);
        await DeleteTenantRowsAsync<FlowVersion>(tenantId);
        await DeleteTenantRowsAsync<Flow>(tenantId);
        await DeleteTenantRowsAsync<Folder>(tenantId);
        await DeleteTenantRowsAsync<Machine>(tenantId);
        await DeleteTenantRowsAsync<KnowledgeBase>(tenantId);
        await DeleteTenantRowsAsync<Skill>(tenantId);
        await DeleteTenantRowsAsync<Tool>(tenantId);
        await DeleteTenantRowsAsync<ProjectTemplate>(tenantId);
        await DeleteTenantRowsAsync<CodeAuditEntry>(tenantId);
        await DeleteTenantRowsAsync<CodeAuditSettings>(tenantId);
        await DeleteTenantRowsAsync<AgentRiskRegistry>(tenantId);
        await DeleteTenantRowsAsync<VectorStore>(tenantId);
        await DeleteTenantRowsAsync<ConfigStore>(tenantId);
        await DeleteTenantRowsAsync<ApiKey>(tenantId);
        await DeleteTenantRowsAsync<OnPremModel>(tenantId);
        await DeleteTenantRowsAsync<TenantModelProvider>(tenantId);
        await DeleteTenantRowsAsync<TenantVoiceSettings>(tenantId);
        await DeleteTenantRowsAsync<TenantTelephonySetting>(tenantId);
        await DeleteTenantRowsAsync<UserChatProfile>(tenantId);
        await DeleteTenantRowsAsync<VaultCredential>(tenantId);
        await PurgeSkillFoldersAsync(tenantId, actingUserId);
        await DeleteTenantRowsAsync<WorkspaceUser>(tenantId);

        await transaction.CommitAsync();
    }

    // IMPORTANT NOTE: SkillFolder user foreign keys restrict WorkspaceUser deletion, and platform folders must outlive the tenant.
    private async Task PurgeSkillFoldersAsync(Guid tenantId, Guid? actingUserId)
    {
        var tenantUserIds = await _workspaceDbContext.Users
            .IgnoreQueryFilters()
            .Where(user => user.TenantId == tenantId)
            .Select(user => user.Id)
            .ToListAsync();

        await _workspaceDbContext.SkillFolders
            .IgnoreQueryFilters()
            .Where(folder => !folder.IsGlobal && folder.TenantId == tenantId)
            .ExecuteDeleteAsync();

        if (tenantUserIds.Count == 0)
            return;

        var successorId = await FindSkillFolderSuccessorAsync(tenantId, tenantUserIds, actingUserId);
        if (!successorId.HasValue)
        {
            await _workspaceDbContext.SkillFolders
                .IgnoreQueryFilters()
                .Where(folder =>
                    folder.IsGlobal &&
                    (tenantUserIds.Contains(folder.CreatedByUserId) || tenantUserIds.Contains(folder.LastModifiedByUserId)))
                .ExecuteDeleteAsync();
            return;
        }

        await _workspaceDbContext.SkillFolders
            .IgnoreQueryFilters()
            .Where(folder => folder.IsGlobal && tenantUserIds.Contains(folder.CreatedByUserId))
            .ExecuteUpdateAsync(setters => setters.SetProperty(folder => folder.CreatedByUserId, successorId.Value));
        await _workspaceDbContext.SkillFolders
            .IgnoreQueryFilters()
            .Where(folder => folder.IsGlobal && tenantUserIds.Contains(folder.LastModifiedByUserId))
            .ExecuteUpdateAsync(setters => setters.SetProperty(folder => folder.LastModifiedByUserId, successorId.Value));
    }

    private async Task<Guid?> FindSkillFolderSuccessorAsync(Guid tenantId, List<Guid> tenantUserIds, Guid? actingUserId)
    {
        if (actingUserId.HasValue
            && !tenantUserIds.Contains(actingUserId.Value)
            && await _workspaceDbContext.Users
                .IgnoreQueryFilters()
                .AnyAsync(user => user.Id == actingUserId.Value && user.TenantId != tenantId))
        {
            return actingUserId;
        }

        return await _workspaceDbContext.Users
            .IgnoreQueryFilters()
            .Where(user => user.TenantId != tenantId)
            .OrderBy(user => user.Id)
            .Select(user => (Guid?)user.Id)
            .FirstOrDefaultAsync();
    }

    private Task<int> DeleteTenantRowsAsync<TEntity>(Guid tenantId) where TEntity : class
    {
        return _workspaceDbContext.Set<TEntity>()
            .IgnoreQueryFilters()
            .Where(entity => EF.Property<Guid>(entity, "TenantId") == tenantId)
            .ExecuteDeleteAsync();
    }
}
