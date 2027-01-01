using ExecutorLibrary.Helpers;
using WorkspaceAPIs.Features.CloudConnectors.M365.Outlook;
using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;

public class M365AgentToolService : IM365AgentToolService
{
    private const string FailedMessage = "Failed to run the Microsoft 365 tool.";
    private const string VoiceConversationClaim = "conversation_id";

    private readonly ILogger<M365AgentToolService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly ICloudConnectorsVaultCredentialService _vaultCredentialService;
    private readonly IM365ConnectorsService _m365ConnectorsService;
    private readonly IM365OutlookConnectorsService _outlookConnectorsService;
    private readonly IHttpContextAccessor _httpContextAccessor;
    private readonly EnvironmentConfig _environmentConfig;

    public M365AgentToolService(
        ILogger<M365AgentToolService> logger,
        IUnitOfWork unitOfWork,
        ICurrentTenantService currentTenantService,
        IResourceUserAccessService resourceUserAccessService,
        ICloudConnectorsVaultCredentialService vaultCredentialService,
        IM365ConnectorsService m365ConnectorsService,
        IM365OutlookConnectorsService outlookConnectorsService,
        IHttpContextAccessor httpContextAccessor,
        EnvironmentConfig environmentConfig)
    {
        _logger = logger;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _resourceUserAccessService = resourceUserAccessService;
        _vaultCredentialService = vaultCredentialService;
        _m365ConnectorsService = m365ConnectorsService;
        _outlookConnectorsService = outlookConnectorsService;
        _httpContextAccessor = httpContextAccessor;
        _environmentConfig = environmentConfig;
    }

    public async Task<ServiceResponse<CloudConnectorResDto>> RunAgentToolAsync(M365AgentToolReqDto request)
    {
        var serviceResponse = new ServiceResponse<CloudConnectorResDto>
        {
            Data = null,
            StatusCode = 500,
            Message = FailedMessage
        };

        try
        {
            if (!M365AgentToolHelpers.IsAgentToolName(request.Tool))
            {
                return serviceResponse.Update("Unknown Microsoft 365 tool.", 400);
            }

            if (await ResolveAgentAsync(request.AgentId) is not { } agent)
            {
                return serviceResponse.Update("You are not allowed to use this agent's Microsoft 365 tools.", 403);
            }

            var destination = M365AgentToolHelpers.ReadText(request.Arguments, "destination_site");
            var matches = M365AgentToolHelpers
                .CollectEntries(ReactFlowHelper.Parse(agent.Version.ReactFlowObject))
                .Where(entry =>
                    string.Equals(entry.Tool, request.Tool.Trim(), StringComparison.OrdinalIgnoreCase) &&
                    entry.Actions.Contains(request.Action))
                .Select(entry => (
                    Entry: entry,
                    Address: M365AgentToolHelpers.MatchAddress(entry.Addresses, request.Address),
                    Destination: destination.Length == 0 ? null : M365AgentToolHelpers.MatchAddress(entry.Addresses, destination)))
                .Where(match => match.Address is not null && (destination.Length == 0 || match.Destination is not null))
                .ToList();
            if (matches.Count == 0)
            {
                return serviceResponse.Update(
                    "This agent is not set up to run that action on that mailbox or site. " +
                    "Use one of the addresses listed on the tool, and save the agent after changing its tools.",
                    403);
            }

            var refusal = string.Empty;
            foreach (var (entry, address, destinationAddress) in matches)
            {
                var (accessToken, failure) = await GetAccessTokenAsync(agent, entry.CredentialName);
                if (accessToken is null)
                {
                    refusal = failure!;
                    continue;
                }

                return await RunActionAsync(request, address!, destinationAddress, accessToken, serviceResponse);
            }

            return serviceResponse.Update(refusal, 403);
        }
        catch (M365AgentToolException ex)
        {
            serviceResponse.Update(ex.Message, 400);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error running a Microsoft 365 agent tool for agent {AgentId}.", request.AgentId);
            serviceResponse.Update(FailedMessage, 500);
        }

        return serviceResponse;
    }

    private async Task<ServiceResponse<CloudConnectorResDto>> RunActionAsync(
        M365AgentToolReqDto request,
        string address,
        string? destinationAddress,
        string accessToken,
        ServiceResponse<CloudConnectorResDto> serviceResponse)
    {
        JsonDocument result;
        if (M365AgentToolHelpers.IsOutlook(request.Tool))
        {
            var (action, payload) = M365OutlookAgentToolHelpers.BuildRequest(request.Action, address, request.Arguments);
            if (M365OutlookAgentToolHelpers.ActsOnDraftsOnly(action))
            {
                using var message = await HttpClientHelper.GetAsync(
                    $"{_m365ConnectorsService.GRAPH_BASE_URL}/users/{address}/messages/{payload["draftId"]}?$select=isDraft",
                    accessToken) ?? throw new M365AgentToolException("Outlook did not answer.");
                M365OutlookAgentToolHelpers.EnsureDraft(message);
            }

            var response = await _outlookConnectorsService.InvokeWithAccessTokenAsync(
                new CloudConnectorReqDto
                {
                    AgentId = request.AgentId.ToString(),
                    AgentName = request.Tool,
                    Provider = "M365",
                    Action = action.ToString(),
                    Payload = payload,
                },
                accessToken);
            if (response.Data?.Response is not JsonDocument outlookResult)
            {
                return serviceResponse.Update(response.Message, 400);
            }

            result = outlookResult;
        }
        else
        {
            result = M365SharePointAgentToolHelpers.WithoutDownloadLinks(
                await new M365SharePointAgentActions(_m365ConnectorsService.GRAPH_BASE_URL, accessToken)
                    .RunAsync(request.Action, address, destinationAddress, request.Arguments));
        }

        serviceResponse.Data = new CloudConnectorResDto
        {
            Provider = "M365",
            Action = request.Action,
            Response = WithoutEmptyBodyError(result),
        };
        return serviceResponse.Update($"{request.Action} completed.", 200);
    }

    // IMPORTANT NOTE: Graph answers 202 or 204 with no body, which the HTTP helper reports as a 2xx "error";
    // passed on as it is, the model would take a sent email or deleted file for a failure and retry it.
    private static JsonDocument WithoutEmptyBodyError(JsonDocument result)
        => result.RootElement.ValueKind == JsonValueKind.Object &&
            result.RootElement.TryGetProperty("statusCode", out var status) &&
            status.ValueKind == JsonValueKind.Number &&
            status.GetInt32() is >= 200 and < 300
                ? JsonDocument.Parse("""{"status":"success"}""")
                : result;

    private sealed record RunningAgent(Entities.FlowVersion Version, ConfigureEnvironmentType EnvType);

    private async Task<RunningAgent?> ResolveAgentAsync(Guid agentRefId)
    {
        var httpContext = _httpContextAccessor.HttpContext!;
        var tenantId = _currentTenantService.CurrentTenantId;

        var runClaim = await QueueAccessHelpers.GetRunClaimAsync(httpContext, _environmentConfig, _unitOfWork, tenantId);
        if (runClaim is not null)
        {
            var version = await AgentToolCallerHelpers.FindRunVersionAsync(_unitOfWork, runClaim, agentRefId);
            return version is null ? null : new RunningAgent(version, runClaim.EnvType);
        }

        Entities.FlowVersion? agentVersion;
        if (httpContext.User.Identity?.AuthenticationType == AllowVoiceWorkerAttribute.Scheme)
        {
            if (!await IsStudioCallAsync(httpContext.User, tenantId))
            {
                return null;
            }

            agentVersion = await AgentToolCallerHelpers.ResolveVoiceAgentAsync(
                httpContext, _unitOfWork, _resourceUserAccessService, tenantId, agentRefId);
        }
        else
        {
            agentVersion = (await AgentToolCallerHelpers.ResolveUserAgentAsync(
                httpContext, _unitOfWork, _resourceUserAccessService, tenantId, agentRefId))?.Version;
        }

        return agentVersion is null
            ? null
            : new RunningAgent(
                agentVersion,
                agentVersion.IsPublished ? ConfigureEnvironmentType.Prod : ConfigureEnvironmentType.Dev);
    }

    private async Task<bool> IsStudioCallAsync(ClaimsPrincipal user, Guid tenantId)
        => Guid.TryParse(user.FindFirstValue(VoiceConversationClaim), out var conversationId) &&
            await _unitOfWork.ConversationRepo
                .GetByConditionAsync(w =>
                    w.Id == conversationId &&
                    w.TenantId == tenantId &&
                    w.VoiceSource == ConversationVoiceSourceEnum.Studio)
                .IgnoreQueryFilters()
                .AnyAsync();

    private async Task<(string? AccessToken, string? Failure)> GetAccessTokenAsync(RunningAgent agent, string credentialName)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var normalizedName = credentialName.ToLowerInvariant();
        var candidates = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                w.TenantId == tenantId &&
                w.EnvType == agent.EnvType &&
                w.Name.ToLower() == normalizedName)
            .IgnoreQueryFilters()
            .AsNoTracking()
            .ToListAsync();
        var spaceId = agent.Version.Flow!.SpaceId;
        var credential = ResourceFlowAccessHelpers.PickResolvedCredential(
            candidates.Where(w => w.SpaceId == spaceId || w.SpaceId == null), spaceId);
        if (credential is null)
        {
            return (null, CredentialResolution.ToLogMessage(CredentialResolutionReason.NotFound, credentialName));
        }

        var isListedAgent = await _unitOfWork.ResourceFlowAccessRepo
            .GetByConditionAsync(w =>
                w.TenantId == tenantId &&
                w.ResourceType == ResourceTypeEnum.VaultCredential &&
                w.ResourceId == credential.Id &&
                w.FlowId == agent.Version.FlowId)
            .IgnoreQueryFilters()
            .AnyAsync();
        if (credential.IsResourceAccessRestricted && !isListedAgent)
        {
            return (null, $"This agent has not been given access to credential '{credential.Name}' under its Agent access.");
        }

        var isLentToAgent = M365AgentToolHelpers.IsLentToAgent(
            agent.Version.IsPublished, agent.EnvType, credential.IsResourceAccessRestricted, isListedAgent);

        var resolution = await _vaultCredentialService.ResolveAgentCredentialAsync(credential.Id, isLentToAgent);
        var (token, tokenFailure) = await _m365ConnectorsService.TryGetM365AccessTokenAsync(resolution, credential.Name);

        // IMPORTANT NOTE: Microsoft's rejection text names the application's client id, which a caller who
        // borrows the credential must not see.
        var rejected = CredentialResolution.ToLogMessage(CredentialResolutionReason.RejectedUpstream, credential.Name);
        if (!isLentToAgent || tokenFailure?.StartsWith(rejected.TrimEnd('.'), StringComparison.Ordinal) != true)
        {
            return (token, tokenFailure);
        }

        _logger.LogWarning("Lent Microsoft 365 credential rejected: {Reason}", CloudConnectorLogRedactor.SanitizeForLog(tokenFailure));
        return (token, rejected);
    }
}
