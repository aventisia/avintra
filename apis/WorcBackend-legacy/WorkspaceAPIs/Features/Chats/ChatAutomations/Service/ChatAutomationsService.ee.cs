using Microsoft.Extensions.Caching.Memory;
using System.Net;
using JsonSerializer = System.Text.Json.JsonSerializer;

namespace WorkspaceAPIs.Services;

public class ChatAutomationsService : IChatAutomationsService
{
    private const string LlmPipelineClientName = "LLMPipeline";
    private const string TokenAudience = "chat-automations";
    private const string TokenHeaderName = "X-Automation-Token";
    private const string AvailabilityCacheKey = "chat-automations-available";
    private const long MaxRunBytes = 20 * 1024 * 1024;
    private static readonly TimeSpan RunTimeout = TimeSpan.FromMinutes(8);
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    private readonly ILogger<ChatAutomationsService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IUserToolService _userToolService;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly IHttpContextAccessor _httpContextAccessor;
    private readonly IMemoryCache _memoryCache;
    private readonly Guid _userId;
    private readonly Guid _tenantId;

    public ChatAutomationsService(
        ILogger<ChatAutomationsService> logger,
        IUnitOfWork unitOfWork,
        IUserToolService userToolService,
        EnvironmentConfig environmentConfig,
        ICurrentTenantService currentTenantService,
        IHttpClientFactory httpClientFactory,
        IHttpContextAccessor httpContextAccessor,
        IMemoryCache memoryCache)
    {
        _logger = logger;
        _unitOfWork = unitOfWork;
        _userToolService = userToolService;
        _environmentConfig = environmentConfig;
        _currentTenantService = currentTenantService;
        _httpClientFactory = httpClientFactory;
        _httpContextAccessor = httpContextAccessor;
        _memoryCache = memoryCache;
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        _tenantId = Guid.TryParse(httpContextAccessor.HttpContext?.User?.FindFirstValue("tntid"), out var tenantId) ? tenantId : Guid.Empty;
    }

    public async Task<ServiceResponse<IEnumerable<ChatAutomationDto>>> GetChatAutomationsAsync(Guid conversationId, string accessToken)
    {
        var serviceResponse = ServiceResponse<IEnumerable<ChatAutomationDto>>.Create("Failed to fetch automations", 500);

        try
        {
            if (!await IsAvailableAsync(accessToken))
                return serviceResponse.Update(null, 200, []);

            var automations = await Owned()
                .Where(w => w.ConversationId == conversationId)
                .Select(w => new ChatAutomation { Id = w.Id, ConversationId = w.ConversationId, Definition = w.Definition, Files = w.Files, LatestRun = w.LatestRun })
                .ToListAsync();

            return serviceResponse.Update(null, 200, automations.Select(ToDto).ToList());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while fetching automations of conversation {conversationId}", conversationId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ChatAutomationRunContextDto>> GetChatAutomationRunContextAsync(Guid chatAutomationId)
    {
        var serviceResponse = ServiceResponse<ChatAutomationRunContextDto>.Create("Failed to fetch the automation", 500);

        try
        {
            if (!await IsFromLlmPipelineAsync())
                return serviceResponse.Update("Not allowed", 403);

            var automation = await Owned().AsNoTracking().SingleOrDefaultAsync(w => w.Id == chatAutomationId);
            if (automation is null)
                return serviceResponse.Update("Automation not found", 404);

            var definition = JsonNode.Parse(automation.Definition)!;
            var userToolIds = definition["sources"]!.AsArray()
                .Select(source => Guid.TryParse((string?)source?["user_tool_id"], out var id) ? id : Guid.Empty)
                .Where(id => id != Guid.Empty)
                .Distinct()
                .ToList();
            var connectors = await _userToolService.ResolveHomeChatConnectorsAsync(userToolIds, null);

            return serviceResponse.Update(null, 200, new ChatAutomationRunContextDto
            {
                ConversationId = automation.ConversationId,
                Definition = definition,
                Connectors = connectors.Select(connector => (object)new
                {
                    user_tool_id = connector.UserToolId,
                    tool = connector.Name,
                    source = connector.Source,
                    credential_id = connector.CredentialId,
                    credential_type = connector.CredentialType,
                    credential_personal = connector.IsPersonalCredential,
                    actions = connector.Actions.Select(action => new { action = action.Action, approval = action.Approval }).ToList(),
                }).ToList(),
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while fetching automation {chatAutomationId}", chatAutomationId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ChatAutomationRunContentDto>> GetChatAutomationRunFileAsync(Guid chatAutomationId, string outputName, string accessToken)
    {
        var serviceResponse = ServiceResponse<ChatAutomationRunContentDto>.Create("Failed to fetch the file", 500);

        try
        {
            if (!await IsAvailableAsync(accessToken))
                return serviceResponse.Update("Automations are not available", 403);

            var automation = await Owned().AsNoTracking().SingleOrDefaultAsync(w => w.Id == chatAutomationId);
            var run = automation?.LatestRun is null ? null : JsonSerializer.Deserialize<ChatAutomationLatestRunDto>(automation.LatestRun, Json);
            var file = run?.Files.FirstOrDefault(f => f.OutputName == outputName);
            var name = automation is null ? null : ReadFiles(automation).FirstOrDefault(f => f.OutputName == outputName)?.Name;
            var content = automation?.LatestRunContent is null
                ? null
                : JsonSerializer.Deserialize<Dictionary<string, string>>(automation.LatestRunContent, Json)!.GetValueOrDefault(outputName);

            if (file is null || name is null || content is null)
                return serviceResponse.Update("File not found", 404);

            return serviceResponse.Update(null, 200, new ChatAutomationRunContentDto
            {
                Name = name,
                ContentType = file.ContentType,
                SizeBytes = file.SizeBytes,
                BlobPath = $"data:{file.ContentType};base64,{content}",
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while fetching a run file of automation {chatAutomationId}", chatAutomationId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ChatAutomationDto>> InsertChatAutomationAsync(InsertChatAutomationDto insertChatAutomationDto)
    {
        var serviceResponse = ServiceResponse<ChatAutomationDto>.Create("Failed to save the automation", 500);

        try
        {
            if (!await IsFromLlmPipelineAsync())
                return serviceResponse.Update("Not allowed", 403);

            var conversationId = insertChatAutomationDto.ConversationId;
            var ownsConversation = await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w => w.Id == conversationId && w.UserId == _userId)
                .AnyAsync();
            if (!ownsConversation)
                return serviceResponse.Update("Conversation not found", 404);

            var names = insertChatAutomationDto.Files.Select(f => f.Name.ToLowerInvariant()).ToHashSet();
            var replaced = (await Owned().Where(w => w.ConversationId == conversationId).ToListAsync())
                .Where(w => ReadFiles(w).Any(f => names.Contains(f.Name.ToLowerInvariant())))
                .ToList();
            if (replaced.Count > 0)
                _unitOfWork.ChatAutomationRepo.Delete(replaced);

            var automation = new ChatAutomation
            {
                ConversationId = conversationId,
                SpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty ? null : _currentTenantService.CurrentSpaceId,
                TenantId = _tenantId,
                Definition = insertChatAutomationDto.Definition,
                Files = JsonSerializer.Serialize(insertChatAutomationDto.Files, Json),
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
            };
            var dto = ToDto(automation);
            await _unitOfWork.ChatAutomationRepo.InsertAsync(automation);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse.Update("An error occurred while saving changes.", 500);

            dto.Id = automation.Id;
            return serviceResponse.Update("Automation saved", 201, dto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while saving an automation");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<ChatAutomationRunDto>> RunChatAutomationAsync(Guid chatAutomationId, string accessToken)
    {
        var serviceResponse = ServiceResponse<ChatAutomationRunDto>.Create("Failed to run the automation", 500);

        try
        {
            if (!await Owned().AnyAsync(w => w.Id == chatAutomationId))
                return serviceResponse.Update("Automation not found", 404);

            using var client = _httpClientFactory.CreateClient(LlmPipelineClientName);
            client.Timeout = RunTimeout;
            using var request = NewLlmPipelineRequest(HttpMethod.Post, $"automations/{chatAutomationId}/run", accessToken);
            using var response = await client.SendAsync(request);
            if (!response.IsSuccessStatusCode)
                return response.StatusCode == HttpStatusCode.Forbidden
                    ? serviceResponse.Update("Automations are not available", 403)
                    : serviceResponse.Update("The automation could not be run. Try again.", 502);

            var outcome = JsonSerializer.Deserialize<PipelineRun>(await response.Content.ReadAsStringAsync(), Json)!;
            var result = new ChatAutomationRunDto
            {
                Status = outcome.Status,
                Error = outcome.Error,
                Stdout = outcome.Stdout,
                DurationMs = outcome.DurationMs,
            };

            var automation = await Owned().SingleOrDefaultAsync(w => w.Id == chatAutomationId);
            if (automation is null)
                return serviceResponse.Update("The automation changed while it was running. Run it again.", 409);

            if (outcome.Status == "succeeded")
            {
                var files = outcome.Files
                    .Select(f => new ChatAutomationRunFileDto { OutputName = f.OutputName, ContentType = f.ContentType, SizeBytes = Convert.FromBase64String(f.Data).LongLength })
                    .ToList();
                if (files.Sum(f => f.SizeBytes) > MaxRunBytes)
                {
                    result.Status = "failed";
                    result.Error = "The run's files are larger than 20 MB in total.";
                }
                else
                {
                    automation.LatestRun = JsonSerializer.Serialize(new ChatAutomationLatestRunDto
                    {
                        RanAt = DateTimeOffset.UtcNow,
                        DurationMs = outcome.DurationMs,
                        Stdout = outcome.Stdout,
                        Files = files,
                    }, Json);
                    automation.LatestRunContent = JsonSerializer.Serialize(outcome.Files.ToDictionary(f => f.OutputName, f => f.Data), Json);
                    automation.LastModifiedByUserId = _userId;
                    automation.LastModifiedOn = DateTimeOffset.UtcNow;
                    _unitOfWork.ChatAutomationRepo.Update(automation);

                    if (!await _unitOfWork.SaveAsync())
                        return serviceResponse.Update("An error occurred while saving changes.", 500);
                }
            }

            result.Automation = ToDto(automation);
            return serviceResponse.Update(null, 200, result);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error occurred while running automation {chatAutomationId}", chatAutomationId);
            return serviceResponse;
        }
    }

    public async Task RenameFileAsync(Guid conversationId, string oldName, string newName)
    {
        try
        {
            var automations = await Owned().Where(w => w.ConversationId == conversationId).ToListAsync();
            var changed = false;
            foreach (var automation in automations)
            {
                var files = ReadFiles(automation);
                var renamed = files.Where(f => string.Equals(f.Name, oldName, StringComparison.OrdinalIgnoreCase)).ToList();
                if (renamed.Count == 0)
                    continue;

                renamed.ForEach(f => f.Name = newName);
                automation.Files = JsonSerializer.Serialize(files, Json);
                _unitOfWork.ChatAutomationRepo.Update(automation);
                changed = true;
            }

            if (changed && !await _unitOfWork.SaveAsync())
                _logger.LogError("Automations of conversation {conversationId} did not follow a file rename.", conversationId);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Automations of conversation {conversationId} did not follow a file rename.", conversationId);
        }
    }

    public async Task PruneAsync(IReadOnlyCollection<Guid> conversationIds)
    {
        try
        {
            var automations = await Owned().Where(w => conversationIds.Contains(w.ConversationId)).ToListAsync();
            if (automations.Count == 0)
                return;

            var remaining = (await _unitOfWork.ChatArtifactRepo
                    .GetByConditionAsync(w => conversationIds.Contains(w.ConversationId) && w.Origin == "Generated")
                    .Select(w => new { w.ConversationId, w.Name })
                    .ToListAsync())
                .Select(w => (w.ConversationId, Name: w.Name.ToLowerInvariant()))
                .ToHashSet();

            var changed = false;
            foreach (var automation in automations)
            {
                var files = ReadFiles(automation);
                var kept = files.Where(f => remaining.Contains((automation.ConversationId, f.Name.ToLowerInvariant()))).ToList();
                if (kept.Count == files.Count)
                    continue;

                if (kept.Count == 0)
                {
                    _unitOfWork.ChatAutomationRepo.Delete(automation);
                }
                else
                {
                    var definition = JsonNode.Parse(automation.Definition)!;
                    definition["files"] = new JsonArray(kept.Select(f => (JsonNode?)JsonValue.Create(f.OutputName)).ToArray());
                    automation.Definition = definition.ToJsonString();
                    automation.Files = JsonSerializer.Serialize(kept, Json);
                    automation.LatestRun = null;
                    automation.LatestRunContent = null;
                    _unitOfWork.ChatAutomationRepo.Update(automation);
                }

                changed = true;
            }

            if (changed && !await _unitOfWork.SaveAsync())
                _logger.LogError("Automations of deleted chat files could not be removed.");
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Automations of deleted chat files could not be removed.");
        }
    }

    private IQueryable<ChatAutomation> Owned() =>
        _unitOfWork.ChatAutomationRepo.GetByConditionAsync(w => w.Conversation!.UserId == _userId);

    private Task<bool> IsFromLlmPipelineAsync() =>
        CodeAuditIngestTokenHelper.IsValidAsync(_httpContextAccessor.HttpContext, _environmentConfig, _userId, _tenantId, TokenHeaderName, TokenAudience);

    // IMPORTANT NOTE: the sandbox switch and edition are LLM Pipeline settings, so it is asked rather than configured twice.
    private async Task<bool> IsAvailableAsync(string accessToken)
    {
        if (_memoryCache.TryGetValue(AvailabilityCacheKey, out bool available))
            return available;

        using var request = NewLlmPipelineRequest(HttpMethod.Get, "automations/availability", accessToken);
        using var response = await _httpClientFactory.CreateClient(LlmPipelineClientName).SendAsync(request);
        if (!response.IsSuccessStatusCode)
            return false;

        available = (bool?)JsonNode.Parse(await response.Content.ReadAsStringAsync())?["available"] ?? false;
        _memoryCache.Set(AvailabilityCacheKey, available, TimeSpan.FromMinutes(1));
        return available;
    }

    private HttpRequestMessage NewLlmPipelineRequest(HttpMethod method, string path, string accessToken)
    {
        var request = new HttpRequestMessage(method, path);
        if (!string.IsNullOrWhiteSpace(accessToken))
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken.Trim());
        if (_currentTenantService.CurrentSpaceId != Guid.Empty)
            request.Headers.Add("X-Space-Id", _currentTenantService.CurrentSpaceId.ToString());
        request.Headers.Add("X-Env-Type", _currentTenantService.CurrentEnvType == ConfigureEnvironmentType.Prod ? "prod" : "dev");
        return request;
    }

    private static List<ChatAutomationFileDto> ReadFiles(ChatAutomation automation) =>
        JsonSerializer.Deserialize<List<ChatAutomationFileDto>>(automation.Files, Json) ?? [];

    private static ChatAutomationDto ToDto(ChatAutomation automation) => new()
    {
        Id = automation.Id,
        Files = ReadFiles(automation),
        Sources = JsonNode.Parse(automation.Definition)?["sources"]?.AsArray()
            .Select(source => new ChatAutomationSourceDto
            {
                Label = (string?)source?["label"] ?? (string?)source?["name"] ?? string.Empty,
                Reads = new[] { source, source?["for_each"] }
                    .Where(read => read?["tool"] is not null)
                    .Select(read => new ChatAutomationReadDto
                    {
                        Tool = (string)read!["tool"]!,
                        Arguments = read["arguments"]?.ToJsonString() ?? "{}",
                    })
                    .ToList(),
            })
            .ToList() ?? [],
        LatestRun = automation.LatestRun is null ? null : JsonSerializer.Deserialize<ChatAutomationLatestRunDto>(automation.LatestRun, Json),
    };

    private sealed record PipelineRun(string Status, string? Error, string Stdout, long DurationMs, List<PipelineRunFile> Files);

    private sealed record PipelineRunFile(string OutputName, string ContentType, string Data);
}
