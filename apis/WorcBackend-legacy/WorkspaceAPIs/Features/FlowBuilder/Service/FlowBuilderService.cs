using WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;
using ExecutorLibrary.Models;
using ExecutorLibrary.Helpers;
using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Services;

public class FlowBuilderService : IFlowBuilderService
{
    private readonly ILogger<FlowBuilderService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IUserManagementGuardService _userManagementGuardService;
    private readonly IFlowVersionHistoryService _flowVersionHistoryService;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly INotificationEventService _notificationEventService;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly ICollaborationStore _collaborationStore;
    private readonly IVaultCredentialService _vaultCredentialService;
    private readonly IResourceFlowAccessService _resourceFlowAccessService;
    private readonly ITenantModelProviderService _tenantModelProviderService;
    private readonly IPlatformToolTenantService _platformToolTenantService;
    private readonly IPublishProgressService _publishProgressService;
    private readonly ISkillRegistryVersionRecorder _skillRegistryVersionRecorder;
    private readonly Guid _userId;
    private readonly string _userHolderId;
    private static readonly TimeSpan PublishLockWait = TimeSpan.FromSeconds(15);

    private static readonly (string Name, string ReferenceKey)[] PublishResourceGroups =
    {
        ("Tools", "tools"),
        ("Queues", "queues"),
        ("Skills", "skills"),
        ("Key stores", "configStores"),
        ("Knowledge bases", "knowledgeBases"),
        ("Credentials", "credentials"),
    };

    public FlowBuilderService(
        ILogger<FlowBuilderService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        IUserManagementGuardService userManagementGuardService,
        IFlowVersionHistoryService flowVersionHistoryService,
        IResourceUserAccessService resourceUserAccessService,
        INotificationEventService notificationEventService,
        ICurrentTenantService currentTenantService,
        ICollaborationStore collaborationStore,
        IVaultCredentialService vaultCredentialService,
        IResourceFlowAccessService resourceFlowAccessService,
        ITenantModelProviderService tenantModelProviderService,
        IPlatformToolTenantService platformToolTenantService,
        IPublishProgressService publishProgressService,
        ISkillRegistryVersionRecorder skillRegistryVersionRecorder)
    {
        // Set _userId
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        // Collaboration locks are attributed by email (matches the studio frontend and the
        // AgentBuilderHub HolderId), so conflict checks must compare against the email.
        _userHolderId = httpContextAccessor.HttpContext?.User?.FindFirstValue("email")
            ?? httpContextAccessor.HttpContext?.User?.FindFirstValue("uname")
            ?? _userId.ToString();

        _logger = logger;
        _unitOfWork = unitOfWork;
        _userManagementGuardService = userManagementGuardService;
        _flowVersionHistoryService = flowVersionHistoryService;
        _resourceUserAccessService = resourceUserAccessService;
        _notificationEventService = notificationEventService;
        _currentTenantService = currentTenantService;
        _collaborationStore = collaborationStore;
        _vaultCredentialService = vaultCredentialService;
        _resourceFlowAccessService = resourceFlowAccessService;
        _tenantModelProviderService = tenantModelProviderService;
        _platformToolTenantService = platformToolTenantService;
        _publishProgressService = publishProgressService;
        _skillRegistryVersionRecorder = skillRegistryVersionRecorder;
    }

    // Fetch the parent flow details of given parent flow version id
    public async Task<ServiceResponse<FetchParentFlowDto>> FetchParentFlowAsync(Guid parentFlowVersionId)
    {
        var serviceResponse = new ServiceResponse<FetchParentFlowDto>
        {
            Data = null,
            Message = "Failed to fetch parent flow. Please try again.",
        };

        try
        {
            // TODO: Implement access control logic to ensure the user has permission to access the specified subFlowIds.

            // Fetch the parent flow version details based on the provided parentFlowVersionId
            // IMPORTANT: Must use .IgnoreQueryFilters() to bypass TenantId/SpaceId global filters during execution
            var parentFlowVersion = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w => w.Id == parentFlowVersionId)
                .IgnoreQueryFilters()
                .Include(i => i.Flow)
                .SingleOrDefaultAsync();

            if (parentFlowVersion == null)
            {
                serviceResponse.Message = "Parent flow not found.";
                return serviceResponse;
            }

            // Create a FetchParentFlowDto instance with the retrieved details
            var fetchParentFlowDto = new FetchParentFlowDto
            {
                FlowId = parentFlowVersion.FlowId,
                VersionId = parentFlowVersion.Id,
                FlowName = parentFlowVersion.Flow.Name,
                ReactFlowObject = VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(parentFlowVersion.ReactFlowObject),
                InputOutputObject = parentFlowVersion.InputOutputObject
            };

            serviceResponse.Data = fetchParentFlowDto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Parent flow fetched successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex.ToString());
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Fetch the reactFlowObject of given list of flow version ids
    public async Task<ServiceResponse<IEnumerable<FetchSubFlowDto>>> FetchSubFlowsAsync(IEnumerable<Guid> subFlowIds)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = new ServiceResponse<IEnumerable<FetchSubFlowDto>>
        {
            Data = null,
            Message = "Failed to fetch sub-flows. Please try again.",
        };

        try
        {
            var subFlowVersions = await ResourceFlowAccessHelpers.GetAccessibleSubFlowVersionsAsync(
                _unitOfWork,
                _currentTenantService.CurrentTenantId,
                new[] { _userId },
                subFlowIds);
            var subFlows = subFlowVersions
                .Select(s => new FetchSubFlowDto
                {
                    FlowVersionId = s.Id,
                    ReactFlowObject = VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(s.ReactFlowObject),
                    InputOutputObject = s.InputOutputObject,
                })
                .ToList();

            serviceResponse.Data = subFlows;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = subFlows.Count > 0 ? "Sub-flows fetched successfully." : "No sub-flows found.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex.ToString());
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Retrieves the flow version record to load when the user opens it in the studio.
    public async Task<ServiceResponse<LoadFlowDto>> GetFlowToLoadAsync(Guid flowId, Guid? versionId)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = new ServiceResponse<LoadFlowDto>
        {
            Data = null,
            StatusCode = 400
        };

        try
        {
            // Retrieve the flow and ensure it exists.
            // A flow ID is globally unique within a tenant, so the lookup is
            // intentionally NOT scoped to the current space query filter. Space
            // access is enforced separately via GetResourceAccessAsync below.
            var flow = await _unitOfWork.FlowRepo
                .GetByConditionAsync(w => w.Id == flowId)
                .IgnoreQueryFilters()
                .SingleOrDefaultAsync();

            if (flow == null)
            {
                serviceResponse.Message = "Flow not found.";
                return serviceResponse;
            }

            // Validate user's access permissions for viewing the flow
            var (canView, accessLevel) = await _resourceUserAccessService.GetResourceAccessAsync(
                _userId,
                flow.Id,
                ResourceTypeEnum.Flow,
                flow.CreatedByUserId,
                flow.IsTenantWideAccess,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.View,
                    ResourceAccessTypeEnum.Edit,
                });

            if (!canView)
            {
                serviceResponse.Message = "You do not have access to view this flow.";
                return serviceResponse;
            }

            // Attempt to retrieve the latest flow version based on provided conditions.
            // Like the flow, the version lookup is not scoped to the current space
            // query filter because access has already been validated above.
            var flowVersion = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w =>
                    (!versionId.HasValue || w.Id == versionId) &&
                    w.FlowId == flowId &&
                    (
                        !w.IsPublished ||
                        (
                            _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()) ||
                            _userManagementGuardService.HasRole(CustomRolesEnum.TU.ToString())
                        )
                    )
                )
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .Include(i => i.Flow)
                .IgnoreQueryFilters()
                .OrderByDescending(o => o.CreatedOn) // Ensure the latest version is retrieved
                .FirstOrDefaultAsync();

            // No flow version found, log and return response
            if (flowVersion == null)
            {
                serviceResponse.Message = "Flow version does not exist.";
                return serviceResponse;
            }

            // Convert the flow version to a LoadFlowDto instance using the Adapt method
            var loadFlowDto = flowVersion.Adapt<LoadFlowDto>();

            // Set the user's access type in the LoadFlowDto
            // If the user is the creator of the flow, assign 'Owner' access
            // Otherwise, use the access type from FlowUsers or default to null if not found
            loadFlowDto.AccessLevel = flow.CreatedByUserId == _userId ? ResourceAccessTypeEnum.Owner : accessLevel;
            if (loadFlowDto.AccessLevel is not (ResourceAccessTypeEnum.Owner or ResourceAccessTypeEnum.Edit))
                loadFlowDto.ReactFlowObject = VoiceAgentGraphHelpers.RedactTranscriptWebhookSecret(loadFlowDto.ReactFlowObject);

            // Successfully retrieved the flow version, log and return response
            serviceResponse.Data = loadFlowDto;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Flow version retrieved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex.ToString());
            return serviceResponse;
        }

        return serviceResponse;
    }

    // Publishes a flow version based on the specified type (Agent, ChatAgent, VoiceAgent).
    public async Task<ServiceResponse<bool>> PublishFlowVersionAsync(PublishFlowVersionDto publishFlowVersionDto, CancellationToken cancellationToken)
    {
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to publish the flow version. Please try again."
        };

        try
        {
            // Fetch the flow version by ID and FlowId without applying access filters.
            // Access and ownership checks are performed separately so users get meaningful error messages.
            var flowVersion = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w =>
                    w.Id == publishFlowVersionDto.Id &&
                    w.FlowId == publishFlowVersionDto.FlowId)
                .Include(fv => fv.Flow)
                .ThenInclude(flow => flow.FlowUsers)
                .OrderByDescending(fv => fv.CreatedOn)
                .SingleOrDefaultAsync();

            // If the flow version is not found, return a clear existence error.
            if (flowVersion == null)
            {
                serviceResponse.Message = "Flow version does not exist.";
                return serviceResponse;
            }

            // Collaboration guard: publishing is a flow-level action. Block if another
            // user holds a flow-action lock, or any node/edge lock, on this version.
            var publishLock = await GetConflictingLockAsync(flowVersion.Id, flowVersion.ReactFlowObject);
            if (publishLock != null)
            {
                serviceResponse.Message = $"Another user ({publishLock.HolderDisplayName ?? "someone"}) is editing this agent. Publishing is blocked until they finish.";
                serviceResponse.StatusCode = 409;
                return serviceResponse;
            }

            // Verify the user has any access to the flow (owner, edit, or view).
            var (canAccess, accessLevel) = await _resourceUserAccessService.GetResourceAccessAsync(
                _userId,
                flowVersion.Flow.Id,
                ResourceTypeEnum.Flow,
                flowVersion.Flow.CreatedByUserId,
                flowVersion.Flow.IsTenantWideAccess,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.Edit,
                    ResourceAccessTypeEnum.View,
                });

            if (!canAccess)
            {
                _logger.LogWarning("User {UserId} does not have access to flow {FlowId}.", _userId, flowVersion.Flow.Id);
                serviceResponse.Message = "You do not have access to this flow.";
                return serviceResponse;
            }

            // Publishing requires owner-level access.
            var isFlowCreator = flowVersion.Flow.CreatedByUserId == _userId;
            var isFlowUserOwner = flowVersion.Flow.FlowUsers?.Any(w =>
                w.FlowId == flowVersion.Flow.Id &&
                w.UserId == _userId &&
                w.Type == ProjectUserAccessEnum.Owner) ?? false;
            var hasResourceOwnerAccess = accessLevel == ResourceAccessTypeEnum.Owner;

            if (!isFlowCreator && !isFlowUserOwner && !hasResourceOwnerAccess)
            {
                _logger.LogWarning("User {UserId} is not authorized to publish flow {FlowId}.", _userId, flowVersion.Flow.Id);
                serviceResponse.Message = "You do not have permission to publish this flow.";
                return serviceResponse;
            }

            // Re-publishing an already published version is allowed: it acts as an idempotent
            // repair pass that re-collects references and re-creates any missing Production clones.
            var wasAlreadyPublished = flowVersion.IsPublished == true;

            // Validate: ChatAgent and VoiceAgent versions must satisfy the single-node shape so invalid
            // client payloads (e.g. trigger/end/plus nodes, missing AI node) cannot be published
            if (flowVersion.Flow.Type == FlowTypesEnum.ChatAgent)
            {
                var parsedChatFlow = ChatAgentGraphHelpers.TryParseFlow(flowVersion.ReactFlowObject);

                if (ChatAgentGraphHelpers.ValidateChatAgentGraph(parsedChatFlow) is string chatValidationError)
                    return serviceResponse.Update(chatValidationError, 400);
            }

            // VoiceAgent versions must satisfy the single-node shape and carry an
            // introduction whenever the AI speaks first.
            if (flowVersion.Flow.Type == FlowTypesEnum.VoiceAgent)
            {
                var parsedVoiceFlow = VoiceAgentGraphHelpers.TryParseFlow(flowVersion.ReactFlowObject);

                if (VoiceAgentGraphHelpers.ValidateVoiceAgentGraph(parsedVoiceFlow) is string voiceValidationError)
                    return serviceResponse.Update(voiceValidationError, 400);

                if (VoiceAgentGraphHelpers.ValidateVoiceAgentRedaction(parsedVoiceFlow) is string voiceRedactionError)
                    return serviceResponse.Update(voiceRedactionError, 400);

                if (VoiceAgentGraphHelpers.ValidateVoiceAgentConversation(parsedVoiceFlow) is string voiceConversationError)
                    return serviceResponse.Update(voiceConversationError, 400);

                if (VoiceAgentGraphHelpers.ValidateVoiceAgentEngine(parsedVoiceFlow) is string voiceEngineError)
                    return serviceResponse.Update(voiceEngineError, 400);

                var tenantEnabledModels = await _tenantModelProviderService.GetEnabledModelsAsync(null, null);
                if (tenantEnabledModels.Data is null)
                    return serviceResponse.Update(
                        "Voice agent model configuration could not be verified. Please try again.", 500);

                var enabledModelOptions = tenantEnabledModels.Data
                    .Select(model => (
                        Provider: model.ProviderType.ToString(),
                        Model: model.ModelId,
                        Capability: model.Capability?.ToString()));
                if (VoiceAgentGraphHelpers.ValidateVoiceAgentModelsEnabled(parsedVoiceFlow, enabledModelOptions) is string voiceModelError)
                    return serviceResponse.Update(voiceModelError, 400);

                if (VoiceAgentAnalysisHelpers.Validate(
                        VoiceAgentGraphHelpers.GetVoiceAgentNodeConfig(parsedVoiceFlow),
                        enabledModelOptions) is string voiceAnalysisError)
                    return serviceResponse.Update(voiceAnalysisError, 400);

                var tenantSipDomain = await _unitOfWork.TenantTelephonySettingRepo
                    .GetByConditionAsync(existing => existing.TenantId == flowVersion.Flow.TenantId)
                    .IgnoreQueryFilters()
                    .AsNoTracking()
                    .Select(existing => existing.SipDomain)
                    .FirstOrDefaultAsync();

                if (VoiceAgentGraphHelpers.ValidateVoiceAgentEscalation(parsedVoiceFlow, tenantSipDomain) is string voiceEscalationError)
                    return serviceResponse.Update(voiceEscalationError, 400);

                if (VoiceAgentGraphHelpers.ValidateVoiceAgentTranscriptWebhook(parsedVoiceFlow) is string voiceWebhookError)
                    return serviceResponse.Update(voiceWebhookError, 400);

                var managerNodeConfig = VoiceAgentGraphHelpers.GetVoiceAgentNodeConfig(parsedVoiceFlow) ?? new JsonObject();
                var managerTargets = VoiceAgentManagerChainHelpers.GetManagerTargets(managerNodeConfig);
                if (managerTargets.Count > 0)
                {
                    var usesLegacyTarget = !managerNodeConfig.ContainsKey(
                        VoiceAgentGraphHelpers.ManagerAgentsKey);
                    if (usesLegacyTarget
                        && managerTargets.Count == 1
                        && !Guid.TryParse(managerTargets[0], out _))
                    {
                        _logger.LogWarning(
                            "Voice agent flow {FlowId} has a legacy free-text manager target; delegation is disabled.",
                            flowVersion.FlowId);
                    }
                    else if (await ValidateVoiceAgentManagerRegistryAsync(
                                 flowVersion.FlowId,
                                 flowVersion.TenantId,
                                 managerNodeConfig,
                                 enabledModelOptions)
                             is string voiceManagerError)
                    {
                        return serviceResponse.Update(voiceManagerError, 400);
                    }
                }
            }

            // TODO: Bug When there is a call block or call agent node exists then parsed flow is empty
            // Validate flow graph for unpublished flow versions
            // if (flowVersion.IsPublished == false)
            // {
            //     // Get the parsed ReactFlowObject
            //     var parsedFlow = ReactFlowHelper.Parse(flowVersion.ReactFlowObject);

            //     // Validate: Invalid react flow object, return bad request
            //     if (parsedFlow == null || parsedFlow.Nodes == null || parsedFlow.Nodes.Count == 0 || parsedFlow.Edges == null || parsedFlow.Edges.Count == 0)
            //         return serviceResponse.Update(400, "Flow is missing or invalid.");

            //     // Validate: Chat flow contains one or more executable nodes that are desktop-only
            //     if (flowVersion.Flow.Type == FlowTypesEnum.ChatAgent && FlowValidationHelper.DoesFlowContainsAnyDesktopOnlyNode(parsedFlow))
            //         return serviceResponse.Update(400, "Flow contains desktop nodes which cannot be executed via web. Please remove desktop nodes from the flow and try again.");

            //     // Validate: Reject flow execution if it contains only support/placeholder nodes
            //     if (FlowValidationHelper.IsEmptyFlow(parsedFlow))
            //         return serviceResponse.Update(400, "Flow is empty and cannot be published.");

            //     // Validate: Flow graph is invalid (e.g. missing nodes or edges, or edges connecting to non-existing nodes)
            //     if (FlowValidationHelper.IsValidFlowGraph(parsedFlow) is string flowGraphValidationError)
            //         return serviceResponse.Update(400, $"Flow graph is invalid: {flowGraphValidationError}");
            // }

            // Handle publish based on the type specified in the DTO
            switch (publishFlowVersionDto.Type)
            {
                case PublishTypesEnum.Agent:
                case PublishTypesEnum.ChatAgent:
                case PublishTypesEnum.VoiceAgent:
                    // Determine the publish type for logging and message purposes
                    var publishType = publishFlowVersionDto.Type.ToString();

                    // Adapt the DTO values into the flow version object
                    publishFlowVersionDto.Adapt(flowVersion);

                    // Collect references and clone any missing Production resources as one atomic
                    // unit: if cloning or a Production access check fails, the whole publish rolls
                    // back and surfaces as an error instead of leaving a half-published agent. The
                    // Corsair mirror runs after this transaction commits so an external call never
                    // holds it open; the published flag is set only after the mirror succeeds.
                    var credentialsToMirror = new List<VaultCredential>();
                    Dictionary<string, List<string>> references = null!;

                    await _unitOfWork.ExecuteInTransactionAsync(async () =>
                    {
                        await RunPublishPhaseAsync(flowVersion.Id, "collect", null, cancellationToken, async () =>
                        {
                            references = await CollectResourceReferencesAsync(flowVersion.ReactFlowObject, flowVersion.FlowId);
                            await ValidatePublisherToolCredentialAccessAsync(flowVersion.ReactFlowObject);
                        });

                        await EnsurePublishResourcesAsync(
                            flowVersion.Id,
                            references,
                            flowVersion.FlowId,
                            flowVersion.Flow.Name,
                            credentialsToMirror,
                            cancellationToken);
                    });

                    cancellationToken.ThrowIfCancellationRequested();

                    await RunPublishPhaseAsync(flowVersion.Id, "finalize", null, cancellationToken, async () =>
                    {
                        cancellationToken.ThrowIfCancellationRequested();
                        await MirrorProdCredentialsAsync(credentialsToMirror, cancellationToken);
                        // A client that gave up at its timeout must never be told "not published"
                        // while the server is still about to mark the version published.
                        cancellationToken.ThrowIfCancellationRequested();

                        flowVersion.ResourceReferences = System.Text.Json.JsonSerializer.Serialize(references);
                        flowVersion.IsPublished = true;
                        flowVersion.LastModifiedByUserId = _userId;
                        flowVersion.LastModifiedOn = DateTimeOffset.UtcNow;
                        _unitOfWork.FlowVersionRepo.Update(flowVersion);
                        await _unitOfWork.SaveAsync();
                    });

                    // Log success and set response message
                    serviceResponse.Message = wasAlreadyPublished
                        ? $"{publishType} is already published. Production resources were re-verified."
                        : $"{publishType} published successfully.";

                    // Notify the Orchestrator Manager(s) of the tenant that an agent is ready for use.
                    // The publish is already committed, so a notification failure must not report it as failed.
                    if (!wasAlreadyPublished &&
                        (
                            publishFlowVersionDto.Type == PublishTypesEnum.Agent ||
                            publishFlowVersionDto.Type == PublishTypesEnum.ChatAgent ||
                            publishFlowVersionDto.Type == PublishTypesEnum.VoiceAgent)
                        )
                    {
                        try
                        {
                            await _notificationEventService.NotifyAgentPublishedAsync(
                                flowVersion.Flow.TenantId,
                                flowVersion.Flow.Id,
                                flowVersion.Flow.Name);
                        }
                        catch (Exception notificationException)
                        {
                            _logger.LogError(
                                notificationException,
                                "Failed to notify Orchestrator Managers that flow {FlowId} was published.",
                                flowVersion.Flow.Id);
                        }
                    }
                    break;

                default:
                    // Log message for invalid publish type
                    _logger.LogWarning($"Invalid publish type encountered: {publishFlowVersionDto.Type}");
                    serviceResponse.Message = "Invalid publish type provided.";
                    return serviceResponse;
            }

            // Final success response
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
        }
        catch (ResourceFlowAccessDeniedException ex)
        {
            _logger.LogWarning(ex, "Publish blocked by flow access restriction for flow version {FlowVersionId}.", publishFlowVersionDto.Id);
            serviceResponse.Update(ex.Message, 403, false);
        }
        catch (FlowValidationException ex)
        {
            serviceResponse.Update(ex.Message, 400, false);
        }
        catch (OperationCanceledException)
        {
            // The browser closed the request, so nobody receives this response; keep the log quiet.
            _logger.LogDebug("Publish of flow version {FlowVersionId} was cancelled by the caller.", publishFlowVersionDto.Id);
            serviceResponse.Update(
                "The publish was cancelled. The flow was not published; retrying is safe.",
                499,
                false);
        }
        catch (Exception ex)
        {
            // Fail loudly: the clone transaction has rolled back, or (after it committed) the
            // version was never marked published, so retrying is always safe.
            _logger.LogError(ex, "Failed to publish flow version {FlowVersionId}.", publishFlowVersionDto.Id);
            serviceResponse.Update(
                $"{GetPublishFailureDetail(ex)} The flow was not published; retrying is safe.",
                500,
                false);
        }

        return serviceResponse;
    }

    // IMPORTANT NOTE: the publish check loads the same flat registry the runtime
    // resolves, so duplicate, self-reference, stale, or inaccessible managers are
    // caught before callers see them; unpublished managers remain allowed warnings.
    private async Task<string?> ValidateVoiceAgentManagerRegistryAsync(
        Guid flowId,
        Guid tenantId,
        JsonObject nodeConfig,
        IEnumerable<(string Provider, string Model, string? Capability)> enabledModels)
    {
        var registry = await VoiceAgentManagerChainHelpers.LoadManagerRegistryAsync(
            _unitOfWork,
            _resourceUserAccessService,
            flowId,
            nodeConfig,
            _userId,
            tenantId,
            allowUnpublishedManagers: true);

        return registry.Status switch
        {
            VoiceManagerRegistryStatus.Ok =>
                VoiceAgentManagerChainHelpers.ValidateManagerLevels(registry.Levels, enabledModels),
            VoiceManagerRegistryStatus.TooMany =>
                "Agent2Agent handover supports at most 10 agents.",
            VoiceManagerRegistryStatus.Duplicate =>
                "The same agent is selected more than once for Agent2Agent handover.",
            VoiceManagerRegistryStatus.Self =>
                "A voice agent cannot hand over to itself.",
            VoiceManagerRegistryStatus.InvalidTarget =>
                "Every agent selected for Agent2Agent handover must be an available voice agent.",
            VoiceManagerRegistryStatus.NoAccess =>
                "You do not have access to one of the agents selected for Agent2Agent handover.",
            VoiceManagerRegistryStatus.NoVoiceNode =>
                "One of the agents selected for Agent2Agent handover has no Voice AI node.",
            _ => $"Agent2Agent handover agent '{registry.FailedTarget}' must be an available voice agent.",
        };
    }

    // Saves the flow version nodes, edges, and viewport in the background when the user makes changes. 
    // It creates a new flow version and stores version history if changes are detected.
    public async Task<ServiceResponse<bool>> SaveFlowVersionAsync(FlowSilentUpdateDto flowSilentUpdateDto)
    {
        // Initialize ServiceResponse with failed response
        var serviceResponse = new ServiceResponse<bool>
        {
            Data = false,
            Message = "Failed to save the flow version. Please try again."
        };

        try
        {
            // Retrieve the flow and ensure it exists
            var flow = await _unitOfWork.FlowRepo
                .GetByConditionAsync(w => w.Id == flowSilentUpdateDto.Id)
                .SingleOrDefaultAsync();

            if (flow == null)
            {
                serviceResponse.Message = "Flow not found.";
                return serviceResponse;
            }

            // IMPORTANT NOTE: tenant-wide access grants View only, and GetResourceAccessAsync returns
            // success for it whatever levels are asked, so it is not passed here.
            var (canEdit, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _userId,
                flow.Id,
                ResourceTypeEnum.Flow,
                flow.CreatedByUserId,
                false,
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.Edit);

            if (!canEdit)
                return serviceResponse.Update("You do not have permission to edit this flow.", 403);

            // Validate that the flow version exists and is owned by the current user
            var flowVersion = await _unitOfWork.FlowVersionRepo
                .GetByConditionAsync(w =>
                    w.Id == flowSilentUpdateDto.VersionId &&
                    w.FlowId == flowSilentUpdateDto.Id
                )
                .Include(i => i.Flow)
                .OrderByDescending(a => a.CreatedOn)
                .SingleOrDefaultAsync();

            // If no flow version is found, log and return failure
            if (flowVersion == null)
            {
                serviceResponse.Message = "Flow version does not exist.";
                return serviceResponse;
            }

            if (flowVersion.IsPublished)
                return serviceResponse.Update("A published version cannot be changed. Create a new version to edit it.", 409);

            // Collaboration guard: reject the save if another user holds a lock on any
            // node/edge that is being modified, or if a flow-level action lock is held.
            var conflictingLock = await GetConflictingLockAsync(flowVersion.Id, flowSilentUpdateDto.ReactFlowObject);
            if (conflictingLock != null)
            {
                serviceResponse.Message = $"Another user ({conflictingLock.HolderDisplayName ?? "someone"}) is editing this agent. Please wait for them to finish.";
                serviceResponse.StatusCode = 409;
                return serviceResponse;
            }

            flowSilentUpdateDto.VersionId = flowVersion.Id;


            // Create a flow version history record if there are changes in the ReactFlow data
            await _flowVersionHistoryService.CreateHistoryIfReactFlowChangedAsync(flowVersion, flowSilentUpdateDto);

            // Map the updated properties from the DTO to the flow version
            flowSilentUpdateDto.Adapt(flowVersion);
            flowVersion.LastModifiedByUserId = _userId;
            flowVersion.LastModifiedOn = DateTimeOffset.UtcNow;

            // Attempt to update the flow version
            _unitOfWork.FlowVersionRepo.Update(flowVersion);
            // Save changes to the database, log failure if saving fails
            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }


            // Successful save, log and return success
            serviceResponse.Data = true;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Flow version saved successfully.";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex.ToString());
            return serviceResponse;
        }

        return serviceResponse;
    }

    /// <summary>
    /// Checks whether another user holds a lock that conflicts with the incoming save.
    /// A conflict exists if a flow-level action lock is held by another user, or if any
    /// node/edge in the incoming ReactFlowObject is locked by another user.
    /// </summary>
    private async Task<LockDto?> GetConflictingLockAsync(Guid flowVersionId, string? reactFlowObject)
    {
        var locks = await _collaborationStore.GetLocksForFlowAsync(flowVersionId);

        // Flow-level action lock held by another user blocks any save.
        var actionLock = locks.FirstOrDefault(l =>
            l.TargetType == LockTargetType.FlowAction && l.HolderUserId != _userHolderId);
        if (actionLock != null) return actionLock;

        // Collect the node/edge ids present in the incoming object.
        var incomingIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        try
        {
            var flow = ReactFlowHelper.Parse(reactFlowObject);
            if (flow?.Nodes != null)
                foreach (var node in flow.Nodes)
                    if (!string.IsNullOrEmpty(node.Id)) incomingIds.Add(node.Id);
            if (flow?.Edges != null)
                foreach (var edge in flow.Edges)
                    if (!string.IsNullOrEmpty(edge.Id)) incomingIds.Add(edge.Id);
        }
        catch
        {
            // If parsing fails, fall back to a conservative check on all node/edge locks.
        }

        return locks.FirstOrDefault(l =>
            (l.TargetType == LockTargetType.Node || l.TargetType == LockTargetType.Edge) &&
            l.HolderUserId != _userHolderId &&
            (incomingIds.Count == 0 || incomingIds.Contains(l.TargetId)));
    }

    /// <summary>
    /// Parses the flow's ReactFlowObject and collects the referenced resource NAMES keyed by
    /// resource type. All supported resource types are always present; unreferenced types hold
    /// an empty array. Legacy credential GUID values are normalized to names here.
    /// </summary>
    private async Task<Dictionary<string, List<string>>> CollectResourceReferencesAsync(string? reactFlowObject, Guid flowId)
    {
        var flow = ReactFlowHelper.Parse(reactFlowObject);
        var references = ResourceFlowAccessHelpers.CollectReferencedResourceNames(flow);

        if (ResourceFlowAccessHelpers.UsesQueuesTool(flow))
        {
            await AddAssignedQueueReferencesAsync(references["queues"], flowId);
        }

        // Validate credential references: resolve any legacy GUID values to their actual
        // credential names and drop references that no longer resolve in the current env.
        await ValidateCredentialReferencesAsync(references["credentials"]);

        return references;
    }

    // IMPORTANT NOTE: a published agent lends these credentials to everyone who can use it, so the
    // publisher must be able to use each one themselves.
    private async Task ValidatePublisherToolCredentialAccessAsync(string? reactFlowObject)
    {
        var credentialNames = M365AgentToolHelpers.CollectEntries(ReactFlowHelper.Parse(reactFlowObject))
            .Select(entry => entry.CredentialName)
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToList();
        if (credentialNames.Count == 0)
        {
            return;
        }

        var credentials = await ResolveDevVaultCredentialsAsync(credentialNames);
        foreach (var name in credentialNames)
        {
            var canUse = false;
            if (credentials.TryGetValue(name, out var credential))
            {
                (canUse, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                    _userId,
                    credential.Id,
                    ResourceTypeEnum.VaultCredential,
                    credential.CreatedByUserId,
                    credential.IsTenantWideAccess,
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.View,
                    ResourceAccessTypeEnum.Edit);
            }

            if (!canUse)
            {
                throw new ResourceFlowAccessDeniedException(
                    $"Cannot publish: you do not have access to the credential '{name}' used by a Microsoft 365 tool.");
            }
        }
    }

    private async Task AddAssignedQueueReferencesAsync(List<string> queueNames, Guid flowId)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var envType = _currentTenantService.CurrentEnvType;
        var assignedIds = _unitOfWork.ResourceFlowAccessRepo
            .GetByConditionAsync(w =>
                w.TenantId == tenantId &&
                w.ResourceType == ResourceTypeEnum.Queue &&
                w.FlowId == flowId)
            .Select(w => w.ResourceId);

        var assignedNames = await _unitOfWork.QueueRepo
            .GetByConditionAsync(w => w.TenantId == tenantId && w.EnvType == envType && assignedIds.Contains(w.Id))
            .IgnoreQueryFilters()
            .Select(w => w.Name)
            .ToListAsync();

        queueNames.AddRange(assignedNames.Except(queueNames, StringComparer.OrdinalIgnoreCase).ToList());
    }

    /// <summary>
    /// Runs the publish-time Dev access checks, Production clone pass, and Production access
    /// checks for every resource group, reporting each phase for the Studio timeline. The clone
    /// pass runs inside the caller's transaction; it never calls the Corsair sidecar.
    /// </summary>
    private async Task EnsurePublishResourcesAsync(
        Guid flowVersionId,
        Dictionary<string, List<string>> references,
        Guid publishingFlowId,
        string flowName,
        List<VaultCredential> credentialsToMirror,
        CancellationToken cancellationToken)
    {
        var activeGroups = PublishResourceGroups
            .Where(group => references[group.ReferenceKey].Count > 0)
            .Select(group => group.Name)
            .ToList();

        // IMPORTANT NOTE: the plan event is metadata for the Studio timeline, not a phase; it
        // lets the card hide the resource groups this flow does not reference.
        await _publishProgressService.ReportAsync(
            _userId, flowVersionId, "plan", null, "passed", groups: activeGroups);

        Task RunGroupPhase(string phase, string group, string referenceKey, Func<Task> action)
            => references[referenceKey].Count == 0
                ? Task.CompletedTask
                : RunPublishPhaseAsync(flowVersionId, phase, group, cancellationToken, action, activeGroups);

        await RunGroupPhase("dev-access", "Tools", "tools",
            () => ValidateFlowToolAccessAsync(publishingFlowId, references["tools"], flowName));
        await RunGroupPhase("dev-access", "Queues", "queues",
            () => ValidateFlowQueueAccessAsync(publishingFlowId, references["queues"], flowName));
        await RunGroupPhase("dev-access", "Skills", "skills",
            () => ValidateFlowSkillAccessAsync(publishingFlowId, references["skills"], flowName));
        await RunGroupPhase("dev-access", "Key stores", "configStores",
            () => ValidateFlowConfigStoreAccessAsync(publishingFlowId, references["configStores"], flowName));
        await RunGroupPhase("dev-access", "Knowledge bases", "knowledgeBases",
            () => ValidateFlowKnowledgeBaseAccessAsync(publishingFlowId, references["knowledgeBases"], flowName));
        await RunGroupPhase("dev-access", "Credentials", "credentials",
            () => ValidateFlowVaultCredentialAccessAsync(publishingFlowId, references["credentials"], flowName));

        // IMPORTANT NOTE: serialize the clone pass per tenant before taking any clone lock, so two
        // publishes cannot acquire the same resource locks in opposite order and deadlock.
        await AcquirePublishLockAsync(cancellationToken);

        // Ensure PROD clones exist for every referenced resource so the published agent can
        // resolve them in the Production environment. Missing resources are created with
        // EnvType = Prod and their names are retained in the ResourceReferences JSON.
        await RunGroupPhase("clone", "Credentials", "credentials", async () =>
        {
            var missing = await EnsureProdVaultCredentialsAsync(references["credentials"], credentialsToMirror);
            ThrowIfMissing("credential", missing);
        });
        await RunGroupPhase("clone", "Queues", "queues", async () =>
        {
            var missing = await EnsureProdQueuesAsync(references["queues"]);
            ThrowIfMissing("queue", missing);
        });
        await RunGroupPhase("clone", "Tools", "tools", async () =>
        {
            var missing = await EnsureProdToolsAsync(references["tools"]);
            ThrowIfMissing("tool", missing);
        });
        await RunGroupPhase("clone", "Knowledge bases", "knowledgeBases", async () =>
        {
            var missing = await EnsureProdKnowledgeBasesAsync(references["knowledgeBases"], credentialsToMirror);
            ThrowIfMissing("knowledge base", missing);
        });
        await RunGroupPhase("clone", "Skills", "skills", async () =>
        {
            var missing = await EnsureProdSkillsAsync(references["skills"]);
            ThrowIfMissing("skill", missing);
        });
        await RunGroupPhase("clone", "Key stores", "configStores", async () =>
        {
            var missing = await EnsureProdConfigStoresAsync(references["configStores"]);
            ThrowIfMissing("key store", missing);
        });

        // IMPORTANT NOTE: Prod keeps its own restriction flag and OM-set rows, so a Dev-open
        // resource can still be restricted in Prod. Validate Prod after the clones exist,
        // otherwise publish succeeds and the published run fails with the run-time denial.
        await RunGroupPhase("prod-access", "Tools", "tools",
            () => ValidateProdFlowToolAccessAsync(publishingFlowId, references["tools"], flowName));
        await RunGroupPhase("prod-access", "Queues", "queues",
            () => ValidateProdFlowQueueAccessAsync(publishingFlowId, references["queues"], flowName));
        await RunGroupPhase("prod-access", "Skills", "skills",
            () => ValidateProdFlowSkillAccessAsync(publishingFlowId, references["skills"], flowName));
        await RunGroupPhase("prod-access", "Key stores", "configStores",
            () => ValidateProdFlowConfigStoreAccessAsync(publishingFlowId, references["configStores"], flowName));
        await RunGroupPhase("prod-access", "Knowledge bases", "knowledgeBases",
            () => ValidateProdFlowKnowledgeBaseAccessAsync(publishingFlowId, references["knowledgeBases"], flowName));
        await RunGroupPhase("prod-access", "Credentials", "credentials",
            () => ValidateProdFlowVaultCredentialAccessAsync(publishingFlowId, references["credentials"], flowName));
    }

    /// <summary>
    /// Reports a publish phase around the work it observes. Progress events are informational:
    /// a failure is still thrown so the publish response and transaction stay authoritative.
    /// </summary>
    private async Task RunPublishPhaseAsync(
        Guid flowVersionId,
        string phase,
        string? group,
        CancellationToken cancellationToken,
        Func<Task> action,
        IReadOnlyList<string>? groups = null)
    {
        cancellationToken.ThrowIfCancellationRequested();
        await _publishProgressService.ReportAsync(_userId, flowVersionId, phase, group, "running", groups: groups);

        try
        {
            await action();
            await _publishProgressService.ReportAsync(_userId, flowVersionId, phase, group, "passed", groups: groups);
        }
        catch (Exception ex)
        {
            await _publishProgressService.ReportAsync(_userId, flowVersionId, phase, group, "failed", GetPublishFailureDetail(ex), groups);
            throw;
        }
    }

    internal static string GetPublishFailureDetail(Exception ex)
    {
        // IMPORTANT NOTE: only messages written for the user may reach the browser or the progress
        // channel; an unexpected EF/JSON exception can expose internal type or column detail.
        if (ex is ResourceFlowAccessDeniedException or FlowValidationException ||
            ex.Message.StartsWith("Cannot publish:", StringComparison.Ordinal))
        {
            return ex.Message;
        }

        return "The publish failed. See the server logs for details.";
    }

    private void ThrowIfMissing(string resourceLabel, List<string> missing)
    {
        if (missing.Count > 0)
        {
            throw new InvalidOperationException(
                $"Cannot publish: the following {resourceLabel}(s) were not found in the {_currentTenantService.CurrentEnvType} environment: {string.Join(", ", missing)}.");
        }
    }

    /// <summary>
    /// Mirrors every referenced Production credential to the Corsair sidecar after the clone
    /// transaction commits, retrying so a transient sidecar failure cannot leave a published
    /// agent with an unmirrored credential.
    /// </summary>
    private async Task MirrorProdCredentialsAsync(List<VaultCredential> credentials, CancellationToken cancellationToken)
    {
        foreach (var credential in credentials.DistinctBy(w => w.Id))
        {
            cancellationToken.ThrowIfCancellationRequested();
            var mirrored = false;
            for (var attempt = 1; attempt <= 3 && !mirrored; attempt++)
            {
                mirrored = await _vaultCredentialService.SyncCredentialToCorsairAsync(credential.Id, cancellationToken);
                if (!mirrored && attempt < 3)
                {
                    await Task.Delay(TimeSpan.FromSeconds(attempt), cancellationToken);
                }
            }

            if (!mirrored)
            {
                throw new InvalidOperationException(
                    $"Cannot publish: failed to mirror credential '{credential.Name}' to the Corsair sidecar for the {ConfigureEnvironmentType.Prod} environment.");
            }
        }
    }

    /// <summary>
    /// Normalizes the collected credential references. Legacy rows may store a GUID instead of a
    /// name; those are resolved to the actual credential name. References that do not resolve to a
    /// credential in the current environment fail the publish so the published flow never points at
    /// a missing credential.
    /// </summary>
    private async Task ValidateCredentialReferencesAsync(List<string> credentialNames)
    {
        var unresolved = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var tenantId = _currentTenantService.CurrentTenantId;

        for (var i = credentialNames.Count - 1; i >= 0; i--)
        {
            var value = credentialNames[i];
            if (string.IsNullOrWhiteSpace(value))
            {
                credentialNames.RemoveAt(i);
                continue;
            }

            // IMPORTANT NOTE: a legacy value that parses as a GUID can also be a credential name;
            // the name wins so publish and the flow-access gate resolve the same credential.
            var normalizedValue = value.ToLowerInvariant();
            var byName = await _unitOfWork.VaultCredentialRepo
                .GetByConditionAsync(w => w.Name.ToLower() == normalizedValue && w.TenantId == tenantId && w.EnvType == _currentTenantService.CurrentEnvType)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();
            if (byName != null)
            {
                continue;
            }

            // Legacy GUID value -> resolve to the actual credential name.
            if (Guid.TryParse(value, out var guid))
            {
                var byId = await _unitOfWork.VaultCredentialRepo
                    .GetByConditionAsync(w => w.Id == guid && w.TenantId == tenantId && w.EnvType == _currentTenantService.CurrentEnvType)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (byId != null)
                {
                    credentialNames[i] = byId.Name;
                    continue;
                }
            }

            // A reference that does not resolve in the current environment must fail the publish:
            // silently dropping it would publish a flow pointing at a missing credential.
            unresolved.Add(value);
            credentialNames.RemoveAt(i);
        }

        if (unresolved.Count > 0)
            throw new InvalidOperationException(
                $"Cannot publish: the following credential(s) were not found in the {_currentTenantService.CurrentEnvType} environment: {string.Join(", ", unresolved)}.");
    }

    /// <summary>
    /// Resolves each tool name to the Dev tool a publish would use, preferring the current space,
    /// then the Central space, then any other space. Names without a custom tool are absent.
    /// </summary>
    private async Task<Dictionary<string, Tool>> ResolveDevToolsAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var envType = _currentTenantService.CurrentEnvType;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.ToolRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.Type == ComponentTypeEnum.Custom &&
                w.TenantId == tenantId &&
                w.EnvType == envType)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedTool(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateFlowToolAccessAsync(Guid publishingFlowId, List<string> toolNames, string flowName)
    {
        if (toolNames.Count == 0)
        {
            return;
        }

        var devTools = await ResolveDevToolsAsync(toolNames);
        var restrictedTools = devTools.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedTools.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.Tool,
            restrictedTools.Select(w => w.Value.Id));

        foreach (var (name, devTool) in restrictedTools)
        {
            if (!assignedFlowIds.TryGetValue(devTool.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedMessage(flowName, "tool", name, "Tools"));
            }
        }
    }

    /// <summary>
    /// Resolves each queue name to the Dev queue a publish would use, preferring the current space,
    /// then the Central space, then any other space. Names without a queue are absent.
    /// </summary>
    private async Task<Dictionary<string, Queue>> ResolveDevQueuesAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var envType = _currentTenantService.CurrentEnvType;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.QueueRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == envType)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedQueue(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateFlowQueueAccessAsync(Guid publishingFlowId, List<string> queueNames, string flowName)
    {
        if (queueNames.Count == 0)
        {
            return;
        }

        var devQueues = await ResolveDevQueuesAsync(queueNames);
        var restrictedQueues = devQueues.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedQueues.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.Queue,
            restrictedQueues.Select(w => w.Value.Id));

        foreach (var (name, devQueue) in restrictedQueues)
        {
            if (!assignedFlowIds.TryGetValue(devQueue.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedMessage(flowName, "queue", name, "Queues"));
            }
        }
    }

    private async Task<Dictionary<string, Skill>> ResolveDevSkillsAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var envType = _currentTenantService.CurrentEnvType;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.SkillRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.Type == ComponentTypeEnum.Custom &&
                w.TenantId == tenantId &&
                w.EnvType == envType)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedSkill(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateFlowSkillAccessAsync(Guid publishingFlowId, List<string> skillNames, string flowName)
    {
        if (skillNames.Count == 0)
        {
            return;
        }

        var devSkills = await ResolveDevSkillsAsync(skillNames);
        var restrictedSkills = devSkills.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedSkills.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.Skill,
            restrictedSkills.Select(w => w.Value.Id));

        foreach (var (name, devSkill) in restrictedSkills)
        {
            if (!assignedFlowIds.TryGetValue(devSkill.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedMessage(flowName, "skill", name, "Skills"));
            }
        }
    }

    private async Task<Dictionary<string, KnowledgeBase>> ResolveDevKnowledgeBasesAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var envType = _currentTenantService.CurrentEnvType;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.KnowledgeBaseRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == envType)
            .IgnoreQueryFilters()
            .Include(kb => kb.Files)
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedKnowledgeBase(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateFlowKnowledgeBaseAccessAsync(Guid publishingFlowId, List<string> knowledgeBaseNames, string flowName)
    {
        if (knowledgeBaseNames.Count == 0)
        {
            return;
        }

        var devKnowledgeBases = await ResolveDevKnowledgeBasesAsync(knowledgeBaseNames);
        var restrictedKnowledgeBases = devKnowledgeBases.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedKnowledgeBases.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.KnowledgeBase,
            restrictedKnowledgeBases.Select(w => w.Value.Id));

        foreach (var (name, devKnowledgeBase) in restrictedKnowledgeBases)
        {
            if (!assignedFlowIds.TryGetValue(devKnowledgeBase.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedMessage(flowName, "knowledge base", name, "Knowledge Bases"));
            }
        }
    }

    /// <summary>
    /// Resolves each credential name to the Dev credential a publish would use, preferring the current
    /// space, then the Central space, then any other space. Names without a credential are absent.
    /// </summary>
    private async Task<Dictionary<string, VaultCredential>> ResolveDevVaultCredentialsAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var envType = _currentTenantService.CurrentEnvType;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == envType)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedCredential(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private static string FlowNotAssignedMessage(string flowName, string resourceLabel, string resourceName, string configurePage)
        => $"Cannot publish: '{flowName}' is not allowed to use the {resourceLabel} '{resourceName}'. " +
           $"Go to Configure > {configurePage}, open the menu on '{resourceName}', choose Assign Agents and add '{flowName}'. " +
           $"If you cannot, ask the {resourceLabel}'s owner to do it.";

    private static string FlowNotAssignedProdMessage(string flowName, string resourceLabel, string resourceName, string configurePage)
        => $"Cannot publish: '{flowName}' is not allowed to use the {resourceLabel} '{resourceName}' in Production. " +
           $"Go to Configure > {configurePage}, switch to the Production environment, open the menu on '{resourceName}', choose Assign Agents and add '{flowName}'. " +
           $"If you cannot, ask the {resourceLabel}'s owner to do it.";

    private async Task ValidateFlowVaultCredentialAccessAsync(Guid publishingFlowId, List<string> credentialNames, string flowName)
    {
        if (credentialNames.Count == 0)
        {
            return;
        }

        var devVaultCredentials = await ResolveDevVaultCredentialsAsync(credentialNames);
        var restrictedVaultCredentials = devVaultCredentials.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedVaultCredentials.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.VaultCredential,
            restrictedVaultCredentials.Select(w => w.Value.Id));

        foreach (var (name, devVaultCredential) in restrictedVaultCredentials)
        {
            if (!assignedFlowIds.TryGetValue(devVaultCredential.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedMessage(flowName, "credential", name, "Vault"));
            }
        }
    }

    private async Task<Dictionary<string, ConfigStore>> ResolveDevConfigStoresAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var envType = _currentTenantService.CurrentEnvType;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.ConfigStoreRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == envType)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedConfigStore(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateFlowConfigStoreAccessAsync(Guid publishingFlowId, List<string> configStoreNames, string flowName)
    {
        if (configStoreNames.Count == 0)
        {
            return;
        }

        var devConfigStores = await ResolveDevConfigStoresAsync(configStoreNames);
        var restrictedConfigStores = devConfigStores.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedConfigStores.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.ConfigStore,
            restrictedConfigStores.Select(w => w.Value.Id));

        foreach (var (name, devConfigStore) in restrictedConfigStores)
        {
            if (!assignedFlowIds.TryGetValue(devConfigStore.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedMessage(flowName, "key store", name, "Key Store"));
            }
        }
    }

    private async Task<Dictionary<string, Tool>> ResolveProdToolsAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.ToolRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.Type == ComponentTypeEnum.Custom &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedTool(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateProdFlowToolAccessAsync(Guid publishingFlowId, List<string> toolNames, string flowName)
    {
        if (toolNames.Count == 0)
        {
            return;
        }

        var prodTools = await ResolveProdToolsAsync(toolNames);
        var restrictedTools = prodTools.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedTools.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.Tool,
            restrictedTools.Select(w => w.Value.Id));

        foreach (var (name, prodTool) in restrictedTools)
        {
            if (!assignedFlowIds.TryGetValue(prodTool.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedProdMessage(flowName, "tool", name, "Tools"));
            }
        }
    }

    private async Task<Dictionary<string, Queue>> ResolveProdQueuesAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.QueueRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedQueue(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateProdFlowQueueAccessAsync(Guid publishingFlowId, List<string> queueNames, string flowName)
    {
        if (queueNames.Count == 0)
        {
            return;
        }

        var prodQueues = await ResolveProdQueuesAsync(queueNames);
        var restrictedQueues = prodQueues.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedQueues.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.Queue,
            restrictedQueues.Select(w => w.Value.Id));

        foreach (var (name, prodQueue) in restrictedQueues)
        {
            if (!assignedFlowIds.TryGetValue(prodQueue.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedProdMessage(flowName, "queue", name, "Queues"));
            }
        }
    }

    private async Task<Dictionary<string, Skill>> ResolveProdSkillsAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.SkillRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.Type == ComponentTypeEnum.Custom &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedSkill(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateProdFlowSkillAccessAsync(Guid publishingFlowId, List<string> skillNames, string flowName)
    {
        if (skillNames.Count == 0)
        {
            return;
        }

        var prodSkills = await ResolveProdSkillsAsync(skillNames);
        var restrictedSkills = prodSkills.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedSkills.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.Skill,
            restrictedSkills.Select(w => w.Value.Id));

        foreach (var (name, prodSkill) in restrictedSkills)
        {
            if (!assignedFlowIds.TryGetValue(prodSkill.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedProdMessage(flowName, "skill", name, "Skills"));
            }
        }
    }

    private async Task<Dictionary<string, KnowledgeBase>> ResolveProdKnowledgeBasesAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.KnowledgeBaseRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedKnowledgeBase(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateProdFlowKnowledgeBaseAccessAsync(Guid publishingFlowId, List<string> knowledgeBaseNames, string flowName)
    {
        if (knowledgeBaseNames.Count == 0)
        {
            return;
        }

        var prodKnowledgeBases = await ResolveProdKnowledgeBasesAsync(knowledgeBaseNames);
        var restrictedKnowledgeBases = prodKnowledgeBases.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedKnowledgeBases.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.KnowledgeBase,
            restrictedKnowledgeBases.Select(w => w.Value.Id));

        foreach (var (name, prodKnowledgeBase) in restrictedKnowledgeBases)
        {
            if (!assignedFlowIds.TryGetValue(prodKnowledgeBase.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedProdMessage(flowName, "knowledge base", name, "Knowledge Bases"));
            }
        }
    }

    private async Task<Dictionary<string, VaultCredential>> ResolveProdVaultCredentialsAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedCredential(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateProdFlowVaultCredentialAccessAsync(Guid publishingFlowId, List<string> credentialNames, string flowName)
    {
        if (credentialNames.Count == 0)
        {
            return;
        }

        var prodVaultCredentials = await ResolveProdVaultCredentialsAsync(credentialNames);
        var restrictedVaultCredentials = prodVaultCredentials.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedVaultCredentials.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.VaultCredential,
            restrictedVaultCredentials.Select(w => w.Value.Id));

        foreach (var (name, prodVaultCredential) in restrictedVaultCredentials)
        {
            if (!assignedFlowIds.TryGetValue(prodVaultCredential.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedProdMessage(flowName, "credential", name, "Vault"));
            }
        }
    }

    private async Task<Dictionary<string, ConfigStore>> ResolveProdConfigStoresAsync(List<string> names)
    {
        var tenantId = _currentTenantService.CurrentTenantId;
        var targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        var normalizedNames = names.Select(w => w.ToLowerInvariant()).ToList();
        var candidates = await _unitOfWork.ConfigStoreRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        return candidates
            .GroupBy(w => w.Name, StringComparer.OrdinalIgnoreCase)
            .ToDictionary(g => g.Key, g => ResourceFlowAccessHelpers.PickResolvedConfigStore(g, targetSpaceId)!, StringComparer.OrdinalIgnoreCase);
    }

    private async Task ValidateProdFlowConfigStoreAccessAsync(Guid publishingFlowId, List<string> configStoreNames, string flowName)
    {
        if (configStoreNames.Count == 0)
        {
            return;
        }

        var prodConfigStores = await ResolveProdConfigStoresAsync(configStoreNames);
        var restrictedConfigStores = prodConfigStores.Where(w => w.Value.IsResourceAccessRestricted).ToList();
        if (restrictedConfigStores.Count == 0)
        {
            return;
        }

        var assignedFlowIds = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
            ResourceTypeEnum.ConfigStore,
            restrictedConfigStores.Select(w => w.Value.Id));

        foreach (var (name, prodConfigStore) in restrictedConfigStores)
        {
            if (!assignedFlowIds.TryGetValue(prodConfigStore.Id, out var flowIds) || !flowIds.Contains(publishingFlowId))
            {
                throw new ResourceFlowAccessDeniedException(
                    FlowNotAssignedProdMessage(flowName, "key store", name, "Key Store"));
            }
        }
    }

    /// <summary>
    /// Finds or creates the Production clone for each supplied Dev credential in one batched pass,
    /// copying encrypted key-value pairs and access rows. Mirrors are deferred to the finalize
    /// phase so no external call runs inside the publish transaction.
    /// </summary>
    private async Task<Dictionary<Guid, VaultCredential>> EnsureProdCredentialClonesAsync(
        IReadOnlyCollection<VaultCredential> devCredentials,
        List<VaultCredential> credentialsToMirror)
    {
        var result = new Dictionary<Guid, VaultCredential>();
        var distinctDevCredentials = devCredentials
            .GroupBy(w => w.Id)
            .Select(g => g.First())
            .ToList();
        if (distinctDevCredentials.Count == 0)
        {
            return result;
        }

        foreach (var devCredential in distinctDevCredentials)
        {
            await AcquireProdCloneLockAsync("credential", devCredential.Name, devCredential.SpaceId);
        }

        var tenantId = _currentTenantService.CurrentTenantId;
        var normalizedNames = distinctDevCredentials
            .Select(w => w.Name.ToLowerInvariant())
            .Distinct()
            .ToList();
        var prodCandidates = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        var devIds = distinctDevCredentials.Select(w => w.Id).ToList();
        var devKeyValues = await _unitOfWork.EncryptedKeyValueRepo
            .GetByConditionAsync(kv => devIds.Contains(kv.VaultCredentialId))
            .ToListAsync();
        var devFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.VaultCredential, devIds);
        var devUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.VaultCredential, devIds);
        var existingProdIds = prodCandidates.Select(w => w.Id).ToList();
        var prodFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.VaultCredential, existingProdIds);
        var prodUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.VaultCredential, existingProdIds, ignoreQueryFilters: true);

        var newClones = new List<VaultCredential>();
        var newKeyValues = new List<EncryptedKeyValue>();
        var pendingFlowAccesses = new List<ResourceFlowAccess>();
        var pendingUserAccesses = new List<ResourceUserAccess>();

        foreach (var devSecret in distinctDevCredentials)
        {
            var prodSecret = prodCandidates.FirstOrDefault(w =>
                string.Equals(w.Name, devSecret.Name, StringComparison.OrdinalIgnoreCase) &&
                w.SpaceId == devSecret.SpaceId);

            if (prodSecret == null)
            {
                prodSecret = new VaultCredential
                {
                    Id = Guid.NewGuid(),
                    Name = devSecret.Name,
                    Type = devSecret.Type,
                    Description = devSecret.Description,
                    Data = devSecret.Data,
                    UsageCount = 0,
                    IsTenantWideAccess = devSecret.IsTenantWideAccess,
                    IsResourceAccessRestricted = devSecret.IsResourceAccessRestricted,
                    SpaceId = devSecret.SpaceId,
                    EnvType = ConfigureEnvironmentType.Prod,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId,
                };
                newClones.Add(prodSecret);

                newKeyValues.AddRange(devKeyValues
                    .Where(kv => kv.VaultCredentialId == devSecret.Id)
                    .Select(kv => new EncryptedKeyValue
                    {
                        Name = kv.Name,
                        Value = kv.Value,
                        VaultCredentialId = prodSecret.Id,
                    }));

                StageCloneOwner(prodSecret.Id, ResourceTypeEnum.VaultCredential, pendingUserAccesses);
            }

            credentialsToMirror.Add(prodSecret);

            // IMPORTANT NOTE: Sync is add-only: a restriction is never lifted from Dev, and Prod rows set directly by an OM are kept.
            if (devSecret.IsResourceAccessRestricted && !prodSecret.IsResourceAccessRestricted)
            {
                prodSecret.IsResourceAccessRestricted = true;
                if (!newClones.Contains(prodSecret))
                {
                    _unitOfWork.VaultCredentialRepo.Update(prodSecret);
                }
            }

            StageFlowAccessSync(
                devSecret.Id,
                prodSecret.Id,
                ResourceTypeEnum.VaultCredential,
                devFlowAccess,
                prodFlowAccess,
                pendingFlowAccesses);
            StageUserAccessSync(
                devSecret.Id,
                prodSecret.Id,
                ResourceTypeEnum.VaultCredential,
                devUserAccess,
                prodUserAccess,
                pendingUserAccesses);

            result[devSecret.Id] = prodSecret;
        }

        if (newClones.Count > 0)
        {
            await _unitOfWork.VaultCredentialRepo.InsertAsync(newClones);
        }
        if (newKeyValues.Count > 0)
        {
            await _unitOfWork.EncryptedKeyValueRepo.InsertAsync(newKeyValues);
        }
        if (pendingFlowAccesses.Count > 0)
        {
            await _unitOfWork.ResourceFlowAccessRepo.InsertAsync(pendingFlowAccesses);
        }
        if (pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.ResourceUserAccessRepo.InsertAsync(pendingUserAccesses);
        }
        if (newClones.Count > 0 || newKeyValues.Count > 0 || pendingFlowAccesses.Count > 0 || pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.SaveAsync();
        }

        return result;
    }

    private async Task<List<string>> EnsureProdVaultCredentialsAsync(
        List<string> names,
        List<VaultCredential> credentialsToMirror)
    {
        var missing = new List<string>();
        var distinctNames = names
            .Where(w => !string.IsNullOrWhiteSpace(w))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToList();
        if (distinctNames.Count == 0)
        {
            return missing;
        }

        var devCredentials = await ResolveDevVaultCredentialsAsync(distinctNames);
        var devSecrets = new List<VaultCredential>();
        foreach (var name in distinctNames)
        {
            if (devCredentials.TryGetValue(name, out var devSecret))
            {
                devSecrets.Add(devSecret);
            }
            else
            {
                missing.Add($"credential '{name}'");
            }
        }

        await EnsureProdCredentialClonesAsync(devSecrets, credentialsToMirror);
        return missing;
    }

    private async Task<List<string>> EnsureProdQueuesAsync(List<string> names)
    {
        var missing = new List<string>();
        var distinctNames = names.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        if (distinctNames.Count == 0)
        {
            return missing;
        }

        var tenantId = _currentTenantService.CurrentTenantId;
        var devQueues = await ResolveDevQueuesAsync(distinctNames);
        foreach (var devQueue in devQueues.Values)
        {
            await AcquireProdCloneLockAsync("queue", devQueue.Name, devQueue.SpaceId);
        }

        var normalizedNames = distinctNames.Select(w => w.ToLowerInvariant()).ToList();
        var prodQueues = await _unitOfWork.QueueRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        var devQueueIds = devQueues.Values.Select(w => w.Id).Distinct().ToList();
        var prodQueueIds = prodQueues.Select(w => w.Id).ToList();
        var devQueueUsers = await LoadQueueUsersAsync(devQueueIds);
        var prodQueueUsers = await LoadQueueUsersAsync(prodQueueIds);
        var devFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.Queue, devQueueIds);
        var prodFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.Queue, prodQueueIds);
        var devUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.Queue, devQueueIds);
        var prodUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.Queue, prodQueueIds, ignoreQueryFilters: true);

        var newQueues = new List<Queue>();
        var pendingQueueUsers = new List<QueueUser>();
        var pendingFlowAccesses = new List<ResourceFlowAccess>();
        var pendingUserAccesses = new List<ResourceUserAccess>();

        foreach (var name in distinctNames)
        {
            if (!devQueues.TryGetValue(name, out var devQueue))
            {
                missing.Add($"queue '{name}'");
                continue;
            }

            var prodQueue = prodQueues.FirstOrDefault(w =>
                string.Equals(w.Name, devQueue.Name, StringComparison.OrdinalIgnoreCase) &&
                w.SpaceId == devQueue.SpaceId);
            if (prodQueue == null)
            {
                prodQueue = new Queue
                {
                    Id = Guid.NewGuid(),
                    Name = devQueue.Name,
                    Type = devQueue.Type,
                    ProcessingMode = devQueue.ProcessingMode,
                    RouteToQueues = devQueue.RouteToQueues,
                    Description = devQueue.Description,
                    IsUniqueReferencesEnforced = devQueue.IsUniqueReferencesEnforced,
                    IsStoredEncrypted = devQueue.IsStoredEncrypted,
                    ShouldRetryFailedItems = devQueue.ShouldRetryFailedItems,
                    ShouldRetryAbandonedItems = devQueue.ShouldRetryAbandonedItems,
                    MaximumRetryAttempts = devQueue.MaximumRetryAttempts,
                    InputSchema = devQueue.InputSchema,
                    OutputSchema = devQueue.OutputSchema,
                    Statuses = devQueue.Statuses,
                    IsTenantWideAccess = devQueue.IsTenantWideAccess,
                    IsResourceAccessRestricted = devQueue.IsResourceAccessRestricted,
                    CredentialName = devQueue.CredentialName,
                    SpaceId = devQueue.SpaceId,
                    EnvType = ConfigureEnvironmentType.Prod,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId
                };
                newQueues.Add(prodQueue);
                StageCloneOwner(prodQueue.Id, ResourceTypeEnum.Queue, pendingUserAccesses);
            }
            // IMPORTANT NOTE: Sync is add-only: a restriction is never lifted from Dev, and Prod rows set directly by an OM are kept.
            else if (devQueue.IsResourceAccessRestricted && !prodQueue.IsResourceAccessRestricted)
            {
                prodQueue.IsResourceAccessRestricted = true;
                _unitOfWork.QueueRepo.Update(prodQueue);
            }

            StageFlowAccessSync(
                devQueue.Id,
                prodQueue.Id,
                ResourceTypeEnum.Queue,
                devFlowAccess,
                prodFlowAccess,
                pendingFlowAccesses);
            StageUserAccessSync(
                devQueue.Id,
                prodQueue.Id,
                ResourceTypeEnum.Queue,
                devUserAccess,
                prodUserAccess,
                pendingUserAccesses);
            StageQueueUsers(devQueue.Id, prodQueue.Id, devQueueUsers, prodQueueUsers, pendingQueueUsers);
        }

        if (newQueues.Count > 0)
        {
            await _unitOfWork.QueueRepo.InsertAsync(newQueues);
        }
        if (pendingFlowAccesses.Count > 0)
        {
            await _unitOfWork.ResourceFlowAccessRepo.InsertAsync(pendingFlowAccesses);
        }
        if (pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.ResourceUserAccessRepo.InsertAsync(pendingUserAccesses);
        }
        if (pendingQueueUsers.Count > 0)
        {
            await _unitOfWork.QueueUserRepo.InsertAsync(pendingQueueUsers);
        }
        if (newQueues.Count > 0 || pendingFlowAccesses.Count > 0 || pendingUserAccesses.Count > 0 || pendingQueueUsers.Count > 0)
        {
            await _unitOfWork.SaveAsync();
        }

        return missing;
    }

    private async Task<Dictionary<Guid, List<QueueUser>>> LoadQueueUsersAsync(IReadOnlyCollection<Guid> queueIds)
    {
        var ids = queueIds.Distinct().ToList();
        if (ids.Count == 0)
        {
            return new Dictionary<Guid, List<QueueUser>>();
        }

        var rows = await _unitOfWork.QueueUserRepo
            .GetByConditionAsync(qu => ids.Contains(qu.QueueId))
            .ToListAsync();
        return rows
            .GroupBy(qu => qu.QueueId)
            .ToDictionary(g => g.Key, g => g.ToList());
    }

    private void StageQueueUsers(
        Guid devQueueId,
        Guid prodQueueId,
        IReadOnlyDictionary<Guid, List<QueueUser>> sourceByQueueId,
        IReadOnlyDictionary<Guid, List<QueueUser>> existingByQueueId,
        List<QueueUser> pendingQueueUsers)
    {
        if (!sourceByQueueId.TryGetValue(devQueueId, out var sourceUsers) || sourceUsers.Count == 0)
        {
            return;
        }

        var existingUserIds = existingByQueueId.TryGetValue(prodQueueId, out var existing)
            ? existing.Select(qu => qu.UserId).ToHashSet()
            : new HashSet<Guid>();

        pendingQueueUsers.AddRange(sourceUsers
            .Where(qu => !existingUserIds.Contains(qu.UserId) &&
                         !pendingQueueUsers.Any(p => p.QueueId == prodQueueId && p.UserId == qu.UserId))
            .Select(qu => new QueueUser
            {
                QueueId = prodQueueId,
                UserId = qu.UserId,
                AccessType = qu.AccessType,
                TenantId = qu.TenantId,
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId
            }));
    }

    private async Task<List<string>> EnsureProdToolsAsync(List<string> names)
    {
        var missing = new List<string>();
        var distinctNames = names.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        if (distinctNames.Count == 0)
        {
            return missing;
        }

        await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();
        var tenantId = _currentTenantService.CurrentTenantId;
        var devTools = await ResolveDevToolsAsync(distinctNames);
        foreach (var devTool in devTools.Values)
        {
            await AcquireProdCloneLockAsync("tool", devTool.Name, devTool.SpaceId);
        }

        var normalizedNames = distinctNames.Select(w => w.ToLowerInvariant()).ToList();
        var prodTools = await _unitOfWork.ToolRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.Type == ComponentTypeEnum.Custom &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        var unresolvedNames = distinctNames
            .Where(name => !devTools.TryGetValue(name, out var devTool) || devTool == null)
            .ToList();
        var platformToolNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var libraryToolNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (unresolvedNames.Count > 0)
        {
            var trimmedUnresolvedNames = unresolvedNames.Select(w => w.Trim().ToLowerInvariant()).ToList();
            platformToolNames.UnionWith(await _unitOfWork.ToolRepo
                .GetByConditionAsync(w =>
                    trimmedUnresolvedNames.Contains(w.Name.ToLower()) &&
                    w.Type == ComponentTypeEnum.Platform &&
                    w.TenantId == Guid.Empty &&
                    w.SpaceId == null)
                .IgnoreQueryFilters()
                .Select(w => w.Name)
                .ToListAsync());

            var enabledLibraryToolIds = await _platformToolTenantService.GetEnabledToolIdsAsync();
            libraryToolNames.UnionWith(await _unitOfWork.PlatformToolRepo
                .GetByConditionAsync(w =>
                    trimmedUnresolvedNames.Contains(w.Name.ToLower()) &&
                    !w.IsDisabled &&
                    enabledLibraryToolIds.Contains(w.Id))
                .Select(w => w.Name)
                .ToListAsync());
        }

        var devToolIds = devTools.Values.Where(w => w != null).Select(w => w!.Id).Distinct().ToList();
        var prodToolIds = prodTools.Select(w => w.Id).ToList();
        var devFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.Tool, devToolIds);
        var prodFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.Tool, prodToolIds);
        var devUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.Tool, devToolIds);
        var prodUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.Tool, prodToolIds, ignoreQueryFilters: true);

        var newTools = new List<Tool>();
        var pendingFlowAccesses = new List<ResourceFlowAccess>();
        var pendingUserAccesses = new List<ResourceUserAccess>();

        foreach (var name in distinctNames)
        {
            if (!devTools.TryGetValue(name, out var devTool) || devTool == null)
            {
                // IMPORTANT NOTE: platform's default tools are tenant-agnostic (TenantId = Guid.Empty,
                // SpaceId = null) and available in every environment, so they never need a Production clone.
                if (platformToolNames.Contains(name.Trim()) || libraryToolNames.Contains(name.Trim()))
                {
                    continue;
                }

                missing.Add($"tool '{name}'");
                continue;
            }

            var prodTool = prodTools.FirstOrDefault(w =>
                string.Equals(w.Name, devTool.Name, StringComparison.OrdinalIgnoreCase) &&
                w.SpaceId == devTool.SpaceId);
            if (prodTool == null)
            {
                prodTool = new Tool
                {
                    Id = Guid.NewGuid(),
                    Name = devTool.Name,
                    Description = devTool.Description,
                    Type = devTool.Type,
                    BaseUrl = devTool.BaseUrl,
                    OpenApiSpec = devTool.OpenApiSpec,
                    ParsedSchema = devTool.ParsedSchema,
                    AuthenticationType = devTool.AuthenticationType,
                    CredentialName = devTool.CredentialName,
                    FollowRedirects = devTool.FollowRedirects,
                    IsTenantWideAccess = devTool.IsTenantWideAccess,
                    IsActive = devTool.IsActive,
                    IsVerified = devTool.IsVerified,
                    IsResourceAccessRestricted = devTool.IsResourceAccessRestricted,
                    SpaceId = devTool.SpaceId,
                    EnvType = ConfigureEnvironmentType.Prod,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId,
                };
                newTools.Add(prodTool);
                StageCloneOwner(prodTool.Id, ResourceTypeEnum.Tool, pendingUserAccesses);
            }
            // IMPORTANT NOTE: Sync is add-only: a restriction is never lifted from Dev, and Prod rows set directly by an OM are kept.
            else if (devTool.IsResourceAccessRestricted && !prodTool.IsResourceAccessRestricted)
            {
                prodTool.IsResourceAccessRestricted = true;
                _unitOfWork.ToolRepo.Update(prodTool);
            }

            StageFlowAccessSync(
                devTool.Id,
                prodTool.Id,
                ResourceTypeEnum.Tool,
                devFlowAccess,
                prodFlowAccess,
                pendingFlowAccesses);
            StageUserAccessSync(
                devTool.Id,
                prodTool.Id,
                ResourceTypeEnum.Tool,
                devUserAccess,
                prodUserAccess,
                pendingUserAccesses);
        }

        if (newTools.Count > 0)
        {
            await _unitOfWork.ToolRepo.InsertAsync(newTools);
        }
        if (pendingFlowAccesses.Count > 0)
        {
            await _unitOfWork.ResourceFlowAccessRepo.InsertAsync(pendingFlowAccesses);
        }
        if (pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.ResourceUserAccessRepo.InsertAsync(pendingUserAccesses);
        }
        if (newTools.Count > 0 || pendingFlowAccesses.Count > 0 || pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.SaveAsync();
        }

        return missing;
    }

    private async Task<List<string>> EnsureProdKnowledgeBasesAsync(
        List<string> names,
        List<VaultCredential> credentialsToMirror)
    {
        var missing = new List<string>();
        var distinctNames = names.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        if (distinctNames.Count == 0)
        {
            return missing;
        }

        var tenantId = _currentTenantService.CurrentTenantId;
        var devKnowledgeBases = await ResolveDevKnowledgeBasesAsync(distinctNames);
        foreach (var devKnowledgeBase in devKnowledgeBases.Values)
        {
            await AcquireProdCloneLockAsync("knowledge-base", devKnowledgeBase.Name, devKnowledgeBase.SpaceId);
        }

        var normalizedNames = distinctNames.Select(w => w.ToLowerInvariant()).ToList();
        var prodKnowledgeBases = await _unitOfWork.KnowledgeBaseRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        var devKnowledgeBaseIds = devKnowledgeBases.Values.Select(w => w.Id).Distinct().ToList();
        var prodKnowledgeBaseIds = prodKnowledgeBases.Select(w => w.Id).ToList();
        var devFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.KnowledgeBase, devKnowledgeBaseIds);
        var prodFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.KnowledgeBase, prodKnowledgeBaseIds);
        var devUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.KnowledgeBase, devKnowledgeBaseIds);
        var prodUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.KnowledgeBase, prodKnowledgeBaseIds, ignoreQueryFilters: true);
        var prodFileNames = await LoadKnowledgeBaseFileNamesAsync(prodKnowledgeBaseIds);

        var newKnowledgeBases = new List<KnowledgeBase>();
        var pendingFiles = new List<KnowledgeBaseFile>();
        var pendingVectors = new List<VectorStore>();
        var pendingFlowAccesses = new List<ResourceFlowAccess>();
        var pendingUserAccesses = new List<ResourceUserAccess>();

        var knowledgeBasesToCreate = distinctNames
            .Where(devKnowledgeBases.ContainsKey)
            .Select(name => devKnowledgeBases[name])
            .Where(devKb => !prodKnowledgeBases.Any(prodKb =>
                string.Equals(prodKb.Name, devKb.Name, StringComparison.OrdinalIgnoreCase) &&
                prodKb.SpaceId == devKb.SpaceId))
            .ToList();
        var credentialIdsToClone = knowledgeBasesToCreate
            .SelectMany(devKb => new[] { devKb.EmbeddingCredentialId, devKb.StoreCredentialId })
            .Where(credentialId => credentialId.HasValue && credentialId.Value != Guid.Empty)
            .Select(credentialId => credentialId!.Value)
            .Distinct()
            .ToList();
        var prodCredentialIds = await ResolveProdCredentialIdMapAsync(credentialIdsToClone, credentialsToMirror);
        // IMPORTANT NOTE: mirror the credentials the Production KB actually references, not the
        // current Dev mapping, so a retry after a mirror failure still mirrors an existing clone's
        // credential even when the Dev credential changed in between.
        var prodKnowledgeBaseCredentialIds = new HashSet<Guid>();

        foreach (var name in distinctNames)
        {
            if (!devKnowledgeBases.TryGetValue(name, out var devKb))
            {
                missing.Add($"knowledge base '{name}'");
                continue;
            }

            // External vector stores (e.g. qdrant) keep their vectors outside Postgres and cannot be
            // copied into Prod. Fail the publish instead of pointing the agent at an empty
            // Production knowledge base.
            if (devKb.VectorStore != VectorStoreEnum.pgvector)
                throw new InvalidOperationException(
                    $"Cannot publish: knowledge base '{devKb.Name}' uses the '{devKb.VectorStore}' vector store, whose vectors cannot be copied to Production. Switch it to pgvector or remove it from the flow.");

            var prodKb = prodKnowledgeBases.FirstOrDefault(w =>
                string.Equals(w.Name, devKb.Name, StringComparison.OrdinalIgnoreCase) &&
                w.SpaceId == devKb.SpaceId);
            if (prodKb == null)
            {
                prodKb = new KnowledgeBase
                {
                    Id = Guid.NewGuid(),
                    Name = devKb.Name,
                    Description = devKb.Description,
                    VectorStore = devKb.VectorStore,
                    EmbeddingProvider = devKb.EmbeddingProvider,
                    EmbeddingModel = devKb.EmbeddingModel,
                    EmbeddingCredentialId = ResolveMappedProdCredentialId(devKb.EmbeddingCredentialId, prodCredentialIds),
                    StoreCredentialId = ResolveMappedProdCredentialId(devKb.StoreCredentialId, prodCredentialIds),
                    CollectionName = devKb.CollectionName,
                    VectorStoreConfig = devKb.VectorStoreConfig,
                    IsTenantWideAccess = devKb.IsTenantWideAccess,
                    IsResourceAccessRestricted = devKb.IsResourceAccessRestricted,
                    SpaceId = devKb.SpaceId,
                    EnvType = ConfigureEnvironmentType.Prod,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId,
                };
                newKnowledgeBases.Add(prodKb);
                StageCloneOwner(prodKb.Id, ResourceTypeEnum.KnowledgeBase, pendingUserAccesses);
            }
            // IMPORTANT NOTE: Sync is add-only: a restriction is never lifted from Dev, and Prod rows set directly by an OM are kept.
            else if (devKb.IsResourceAccessRestricted && !prodKb.IsResourceAccessRestricted)
            {
                prodKb.IsResourceAccessRestricted = true;
                _unitOfWork.KnowledgeBaseRepo.Update(prodKb);
            }

            if (prodKb.EmbeddingCredentialId is { } embeddingCredentialId && embeddingCredentialId != Guid.Empty)
            {
                prodKnowledgeBaseCredentialIds.Add(embeddingCredentialId);
            }
            if (prodKb.StoreCredentialId is { } storeCredentialId && storeCredentialId != Guid.Empty)
            {
                prodKnowledgeBaseCredentialIds.Add(storeCredentialId);
            }

            StageFlowAccessSync(
                devKb.Id,
                prodKb.Id,
                ResourceTypeEnum.KnowledgeBase,
                devFlowAccess,
                prodFlowAccess,
                pendingFlowAccesses);
            StageUserAccessSync(
                devKb.Id,
                prodKb.Id,
                ResourceTypeEnum.KnowledgeBase,
                devUserAccess,
                prodUserAccess,
                pendingUserAccesses);
            StageKnowledgeBaseFiles(devKb, prodKb, prodFileNames, pendingFiles);
            await StageProdKnowledgeBaseVectorsAsync(devKb, prodKb, pendingVectors);
        }

        if (newKnowledgeBases.Count > 0)
        {
            await _unitOfWork.KnowledgeBaseRepo.InsertAsync(newKnowledgeBases);
        }
        if (pendingFiles.Count > 0)
        {
            await _unitOfWork.KnowledgeBaseFileRepo.InsertAsync(pendingFiles);
        }
        if (pendingVectors.Count > 0)
        {
            await _unitOfWork.VectorStoreRepo.InsertAsync(pendingVectors);
        }
        if (pendingFlowAccesses.Count > 0)
        {
            await _unitOfWork.ResourceFlowAccessRepo.InsertAsync(pendingFlowAccesses);
        }
        if (pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.ResourceUserAccessRepo.InsertAsync(pendingUserAccesses);
        }
        if (newKnowledgeBases.Count > 0 || pendingFiles.Count > 0 || pendingVectors.Count > 0 ||
            pendingFlowAccesses.Count > 0 || pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.SaveAsync();
        }

        await AddProdKnowledgeBaseCredentialsToMirrorAsync(prodKnowledgeBaseCredentialIds, credentialsToMirror);

        return missing;
    }

    private async Task<Dictionary<Guid, HashSet<string>>> LoadKnowledgeBaseFileNamesAsync(IReadOnlyCollection<Guid> knowledgeBaseIds)
    {
        var ids = knowledgeBaseIds.Distinct().ToList();
        if (ids.Count == 0)
        {
            return new Dictionary<Guid, HashSet<string>>();
        }

        var rows = await _unitOfWork.KnowledgeBaseFileRepo
            .GetByConditionAsync(f => ids.Contains(f.KnowledgeBaseId))
            .Select(f => new { f.KnowledgeBaseId, f.FileName })
            .ToListAsync();
        return rows
            .GroupBy(f => f.KnowledgeBaseId)
            .ToDictionary(
                g => g.Key,
                g => g.Select(f => f.FileName).ToHashSet(StringComparer.OrdinalIgnoreCase));
    }

    /// <summary>
    /// Copies the source knowledge base's file metadata onto its Production twin. File content is
    /// never stored, so only metadata/status is mirrored; names already present are skipped.
    /// </summary>
    private void StageKnowledgeBaseFiles(
        KnowledgeBase devKb,
        KnowledgeBase prodKb,
        IReadOnlyDictionary<Guid, HashSet<string>> existingFileNames,
        List<KnowledgeBaseFile> pendingFiles)
    {
        var sourceFiles = devKb.Files?.ToList() ?? new List<KnowledgeBaseFile>();
        if (sourceFiles.Count == 0)
        {
            return;
        }

        var existing = existingFileNames.TryGetValue(prodKb.Id, out var names)
            ? names
            : new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        pendingFiles.AddRange(sourceFiles
            .Where(f => !existing.Contains(f.FileName) &&
                        !pendingFiles.Any(p => p.KnowledgeBaseId == prodKb.Id &&
                                               string.Equals(p.FileName, f.FileName, StringComparison.OrdinalIgnoreCase)))
            .Select(f => new KnowledgeBaseFile
            {
                TenantId = f.TenantId,
                SpaceId = f.SpaceId,
                KnowledgeBaseId = prodKb.Id,
                FileName = f.FileName,
                Extension = f.Extension,
                ContentType = f.ContentType,
                SizeInBytes = f.SizeInBytes,
                ChunksCount = f.ChunksCount,
                Status = f.Status,
                VectorizationErrorMessage = f.VectorizationErrorMessage,
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
            }));
    }

    /// <summary>
    /// Copies the source knowledge base's pgvector rows into Production. Vectors are keyed by the
    /// kb_name stored in Metadata (there is no KB foreign key) and re-embedding is impossible because
    /// the source file content is discarded, so the rows are physically duplicated with
    /// Metadata.env_type rewritten to "prod".
    /// </summary>
    private async Task StageProdKnowledgeBaseVectorsAsync(
        KnowledgeBase devKb,
        KnowledgeBase prodKb,
        List<VectorStore> pendingVectors)
    {
        var sourceVectors = await LoadVectorsForKnowledgeBaseAsync(devKb.Name);
        var devEnv = _currentTenantService.CurrentEnvType.ToString().ToLowerInvariant();
        var devVectors = sourceVectors
            .Where(vs => string.Equals(VectorStoreMetadataHelpers.GetEnvType(vs), devEnv, StringComparison.OrdinalIgnoreCase))
            .ToList();
        if (devVectors.Count == 0)
        {
            return;
        }

        // Skip vectors already mirrored into Prod so republishing stays idempotent.
        var prodKeys = sourceVectors
            .Where(vs => string.Equals(VectorStoreMetadataHelpers.GetEnvType(vs), "prod", StringComparison.OrdinalIgnoreCase))
            .Select(BuildVectorKey)
            .ToHashSet(StringComparer.Ordinal);

        foreach (var vector in devVectors)
        {
            if (prodKeys.Contains(BuildVectorKey(vector)))
            {
                continue;
            }

            pendingVectors.Add(new VectorStore
            {
                Id = Guid.NewGuid(),
                TenantId = vector.TenantId,
                Content = vector.Content,
                Embedding = new Vector(vector.Embedding.ToArray()),
                Metadata = CloneMetadataWithEnvType(vector.Metadata, "prod"),
            });
        }
    }

    private async Task<List<VectorStore>> LoadVectorsForKnowledgeBaseAsync(string knowledgeBaseName)
    {
        var normalizedName = knowledgeBaseName.ToLowerInvariant();
        var vectors = await _unitOfWork.VectorStoreRepo
            .GetByConditionAsync(vs =>
                vs.Metadata != null &&
                vs.Metadata.RootElement.GetProperty("kb_name").GetString() != null &&
                vs.Metadata.RootElement.GetProperty("kb_name").GetString()!.ToLower() == normalizedName)
            .ToListAsync();

        // IMPORTANT NOTE: keep the in-memory comparison so publish matches vectors exactly like the
        // rest of the vector helpers, whatever collation the JSON extraction uses.
        return vectors
            .Where(vs => VectorStoreMetadataHelpers.IsForKnowledgeBase(vs, knowledgeBaseName))
            .ToList();
    }

    private async Task<Dictionary<Guid, Guid>> ResolveProdCredentialIdMapAsync(
        IReadOnlyCollection<Guid> sourceCredentialIds,
        List<VaultCredential> credentialsToMirror)
    {
        var result = new Dictionary<Guid, Guid>();
        var ids = sourceCredentialIds.Distinct().ToList();
        if (ids.Count == 0)
        {
            return result;
        }

        var devCredentials = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                ids.Contains(w.Id) &&
                w.TenantId == _currentTenantService.CurrentTenantId &&
                w.EnvType == _currentTenantService.CurrentEnvType)
            .IgnoreQueryFilters()
            .ToListAsync();
        var resolvedIds = devCredentials.Select(w => w.Id).ToHashSet();
        var missingId = ids.FirstOrDefault(id => !resolvedIds.Contains(id));
        if (missingId != Guid.Empty)
        {
            throw new InvalidOperationException(
                $"Cannot publish: credential '{missingId}' referenced by a knowledge base was not found in the {_currentTenantService.CurrentEnvType} environment.");
        }

        var prodCredentials = await EnsureProdCredentialClonesAsync(devCredentials, credentialsToMirror);
        foreach (var (devCredentialId, prodCredential) in prodCredentials)
        {
            result[devCredentialId] = prodCredential.Id;
        }

        return result;
    }

    private static Guid? ResolveMappedProdCredentialId(Guid? sourceCredentialId, IReadOnlyDictionary<Guid, Guid> prodCredentialIds)
    {
        if (sourceCredentialId is null || sourceCredentialId == Guid.Empty)
        {
            return null;
        }

        if (!prodCredentialIds.TryGetValue(sourceCredentialId.Value, out var prodCredentialId))
        {
            throw new InvalidOperationException(
                $"Cannot publish: the Production clone for credential '{sourceCredentialId}' was not created.");
        }

        return prodCredentialId;
    }

    private async Task AddProdKnowledgeBaseCredentialsToMirrorAsync(
        IReadOnlyCollection<Guid> prodCredentialIds,
        List<VaultCredential> credentialsToMirror)
    {
        var ids = prodCredentialIds.Distinct().ToList();
        if (ids.Count == 0)
        {
            return;
        }

        var tenantId = _currentTenantService.CurrentTenantId;
        var credentials = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                ids.Contains(w.Id) &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();
        var resolvedIds = credentials.Select(w => w.Id).ToHashSet();
        var missingId = ids.FirstOrDefault(id => !resolvedIds.Contains(id));
        if (missingId != Guid.Empty)
        {
            throw new InvalidOperationException(
                $"Cannot publish: credential '{missingId}' referenced by a Production knowledge base was not found in the {ConfigureEnvironmentType.Prod} environment.");
        }

        credentialsToMirror.AddRange(credentials);
    }

    // Identifies a vector within a knowledge base: document name + chunk content.
    private static string BuildVectorKey(VectorStore vectorStore)
    {
        var docName = string.Empty;
        if (vectorStore.Metadata?.RootElement.ValueKind == JsonValueKind.Object &&
            vectorStore.Metadata.RootElement.TryGetProperty("doc_name", out var docNameElement))
        {
            docName = docNameElement.GetString() ?? string.Empty;
        }

        return $"{docName}\u0000{vectorStore.Content}";
    }

    // Copies a vector's metadata JSON and stamps the target environment.
    private static JsonDocument CloneMetadataWithEnvType(JsonDocument? metadata, string envType)
    {
        var node = (metadata is null
            ? null
            : JsonNode.Parse(metadata.RootElement.GetRawText()) as JsonObject) ?? new JsonObject();
        node["env_type"] = envType;
        return JsonDocument.Parse(node.ToJsonString());
    }

    private async Task<List<string>> EnsureProdSkillsAsync(List<string> names)
    {
        var missing = new List<string>();
        var distinctNames = names.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        if (distinctNames.Count == 0)
        {
            return missing;
        }

        var tenantId = _currentTenantService.CurrentTenantId;
        var devSkills = await ResolveDevSkillsAsync(distinctNames);
        foreach (var devSkill in devSkills.Values)
        {
            await AcquireProdCloneLockAsync("skill", devSkill.Name, devSkill.SpaceId);
        }

        var normalizedNames = distinctNames.Select(w => w.ToLowerInvariant()).ToList();
        var prodSkills = await _unitOfWork.SkillRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.Type == ComponentTypeEnum.Custom &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        var unresolvedNames = distinctNames
            .Where(name => !devSkills.TryGetValue(name, out var devSkill) || devSkill == null)
            .ToList();
        var platformSkillNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (unresolvedNames.Count > 0)
        {
            var normalizedUnresolvedNames = unresolvedNames.Select(w => w.ToLowerInvariant()).ToList();
            platformSkillNames.UnionWith(await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    normalizedUnresolvedNames.Contains(w.Name.ToLower()) &&
                    w.Type == ComponentTypeEnum.Platform)
                .IgnoreQueryFilters()
                .Select(w => w.Name)
                .ToListAsync());
        }

        var devSkillIds = devSkills.Values.Where(w => w != null).Select(w => w!.Id).Distinct().ToList();
        var prodSkillIds = prodSkills.Select(w => w.Id).ToList();
        var devSkillFiles = await LoadSkillFilesAsync(devSkillIds);
        var prodSkillFiles = await LoadSkillFilesAsync(prodSkillIds);
        var devFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.Skill, devSkillIds);
        var prodFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.Skill, prodSkillIds);
        var devUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.Skill, devSkillIds);
        var prodUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.Skill, prodSkillIds, ignoreQueryFilters: true);

        var newSkills = new List<Skill>();
        var pendingFiles = new List<SkillFile>();
        var hasSkillFileChanges = false;
        var pendingFlowAccesses = new List<ResourceFlowAccess>();
        var pendingUserAccesses = new List<ResourceUserAccess>();
        var changedProdSkills = new List<(Skill Skill, bool IsNew)>();
        var hasProdSkillChanges = false;

        foreach (var name in distinctNames)
        {
            if (!devSkills.TryGetValue(name, out var devSkill) || devSkill == null)
            {
                if (platformSkillNames.Contains(name))
                {
                    continue;
                }

                missing.Add($"skill '{name}'");
                continue;
            }

            if (devSkill.IsGlobal)
            {
                continue;
            }

            var prodSkill = prodSkills.FirstOrDefault(w =>
                string.Equals(w.Name, devSkill.Name, StringComparison.OrdinalIgnoreCase) &&
                w.SpaceId == devSkill.SpaceId);
            var isNewProdSkill = prodSkill == null;
            var prodSkillChanged = false;
            if (prodSkill == null)
            {
                prodSkill = new Skill
                {
                    Id = Guid.NewGuid(),
                    Name = devSkill.Name,
                    Description = devSkill.Description,
                    FolderId = devSkill.FolderId,
                    Type = devSkill.Type,
                    IsGlobal = devSkill.IsGlobal,
                    IsTenantWideAccess = devSkill.IsTenantWideAccess,
                    IsResourceAccessRestricted = devSkill.IsResourceAccessRestricted,
                    IsActive = devSkill.IsActive,
                    SpaceId = devSkill.SpaceId,
                    EnvType = ConfigureEnvironmentType.Prod,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId,
                };
                newSkills.Add(prodSkill);
                StageCloneOwner(prodSkill.Id, ResourceTypeEnum.Skill, pendingUserAccesses);
            }
            // IMPORTANT NOTE: Sync is add-only: a restriction is never lifted from Dev, and Prod rows set directly by an OM are kept.
            else if (devSkill.IsResourceAccessRestricted && !prodSkill.IsResourceAccessRestricted)
            {
                prodSkill.IsResourceAccessRestricted = true;
                _unitOfWork.SkillRepo.Update(prodSkill);
                hasProdSkillChanges = true;
                prodSkillChanged = true;
            }

            StageFlowAccessSync(
                devSkill.Id,
                prodSkill.Id,
                ResourceTypeEnum.Skill,
                devFlowAccess,
                prodFlowAccess,
                pendingFlowAccesses);
            StageUserAccessSync(
                devSkill.Id,
                prodSkill.Id,
                ResourceTypeEnum.Skill,
                devUserAccess,
                prodUserAccess,
                pendingUserAccesses);
            var prodSkillFilesChanged = StageSkillFiles(devSkill.Id, prodSkill.Id, devSkillFiles, prodSkillFiles, pendingFiles);
            hasSkillFileChanges |= prodSkillFilesChanged;
            if (isNewProdSkill || prodSkillChanged || prodSkillFilesChanged)
                changedProdSkills.Add((prodSkill, isNewProdSkill));
        }

        if (newSkills.Count > 0)
        {
            await _unitOfWork.SkillRepo.InsertAsync(newSkills);
        }
        if (pendingFiles.Count > 0)
        {
            await _unitOfWork.SkillFileRepo.InsertAsync(pendingFiles);
        }
        if (pendingFlowAccesses.Count > 0)
        {
            await _unitOfWork.ResourceFlowAccessRepo.InsertAsync(pendingFlowAccesses);
        }
        if (pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.ResourceUserAccessRepo.InsertAsync(pendingUserAccesses);
        }
        if (newSkills.Count > 0 || pendingFiles.Count > 0 || hasProdSkillChanges || hasSkillFileChanges || pendingFlowAccesses.Count > 0 || pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.SaveAsync();
        }

        foreach (var (changedSkill, isNew) in changedProdSkills.DistinctBy(entry => entry.Skill.Id))
        {
            var prodFiles = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(f => f.SkillId == changedSkill.Id)
                .IgnoreQueryFilters()
                .ToListAsync();
            await _skillRegistryVersionRecorder.RecordSkillVersionAsync(
                changedSkill,
                prodFiles,
                isNew ? "Published skill" : "Published skill changes");
        }

        return missing;
    }

    private async Task<Dictionary<Guid, List<SkillFile>>> LoadSkillFilesAsync(IReadOnlyCollection<Guid> skillIds)
    {
        var ids = skillIds.Distinct().ToList();
        if (ids.Count == 0)
        {
            return new Dictionary<Guid, List<SkillFile>>();
        }

        var rows = await _unitOfWork.SkillFileRepo
            .GetByConditionAsync(f => ids.Contains(f.SkillId))
            .ToListAsync();
        return rows
            .GroupBy(f => f.SkillId)
            .ToDictionary(g => g.Key, g => g.ToList());
    }

    /// <summary>
    /// Copies the source skill's files onto its Production twin, adding new names and syncing the runnable marker on existing ones.
    /// </summary>
    private bool StageSkillFiles(
        Guid devSkillId,
        Guid prodSkillId,
        IReadOnlyDictionary<Guid, List<SkillFile>> sourceFilesBySkillId,
        IReadOnlyDictionary<Guid, List<SkillFile>> existingFilesBySkillId,
        List<SkillFile> pendingFiles)
    {
        if (!sourceFilesBySkillId.TryGetValue(devSkillId, out var sourceFiles) || sourceFiles.Count == 0)
        {
            return false;
        }

        var existing = existingFilesBySkillId.TryGetValue(prodSkillId, out var existingFiles)
            ? existingFiles
                .GroupBy(f => f.FileName, StringComparer.OrdinalIgnoreCase)
                .ToDictionary(g => g.Key, g => g.First(), StringComparer.OrdinalIgnoreCase)
            : new Dictionary<string, SkillFile>(StringComparer.OrdinalIgnoreCase);

        var hasChanges = false;

        foreach (var sourceFile in sourceFiles)
        {
            if (existing.TryGetValue(sourceFile.FileName, out var prodFile))
            {
                if (prodFile.IsRunnable == sourceFile.IsRunnable &&
                    prodFile.RunnablePackages == sourceFile.RunnablePackages &&
                    prodFile.RunnableTimeoutSeconds == sourceFile.RunnableTimeoutSeconds)
                {
                    continue;
                }

                // IMPORTANT NOTE: Prod skill files cannot be edited, so publishing is the only writer of the runnable marker there.
                prodFile.IsRunnable = sourceFile.IsRunnable;
                prodFile.RunnablePackages = sourceFile.RunnablePackages;
                prodFile.RunnableTimeoutSeconds = sourceFile.RunnableTimeoutSeconds;
                prodFile.LastModifiedByUserId = _userId;
                prodFile.LastModifiedOn = DateTimeOffset.UtcNow;
                _unitOfWork.SkillFileRepo.Update(prodFile);
                hasChanges = true;
                continue;
            }

            if (pendingFiles.Any(p => p.SkillId == prodSkillId &&
                                      string.Equals(p.FileName, sourceFile.FileName, StringComparison.OrdinalIgnoreCase)))
            {
                continue;
            }

            pendingFiles.Add(new SkillFile
            {
                TenantId = sourceFile.TenantId,
                SpaceId = sourceFile.SpaceId,
                SkillId = prodSkillId,
                FileName = sourceFile.FileName,
                Content = sourceFile.Content,
                FileType = sourceFile.FileType,
                IsRunnable = sourceFile.IsRunnable,
                RunnablePackages = sourceFile.RunnablePackages,
                RunnableTimeoutSeconds = sourceFile.RunnableTimeoutSeconds,
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
            });
            hasChanges = true;
        }

        return hasChanges;
    }

    private async Task<List<string>> EnsureProdConfigStoresAsync(List<string> names)
    {
        var missing = new List<string>();
        var distinctNames = names.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        if (distinctNames.Count == 0)
        {
            return missing;
        }

        var tenantId = _currentTenantService.CurrentTenantId;
        var devConfigStores = await ResolveDevConfigStoresAsync(distinctNames);
        foreach (var devConfigStore in devConfigStores.Values)
        {
            await AcquireProdCloneLockAsync("config-store", devConfigStore.Name, devConfigStore.SpaceId);
        }

        var normalizedNames = distinctNames.Select(w => w.ToLowerInvariant()).ToList();
        var prodConfigStores = await _unitOfWork.ConfigStoreRepo
            .GetByConditionAsync(w =>
                normalizedNames.Contains(w.Name.ToLower()) &&
                w.TenantId == tenantId &&
                w.EnvType == ConfigureEnvironmentType.Prod)
            .IgnoreQueryFilters()
            .ToListAsync();

        var devConfigStoreIds = devConfigStores.Values.Select(w => w.Id).Distinct().ToList();
        var prodConfigStoreIds = prodConfigStores.Select(w => w.Id).ToList();
        var devFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.ConfigStore, devConfigStoreIds);
        var prodFlowAccess = await LoadFlowAccessByResourceAsync(ResourceTypeEnum.ConfigStore, prodConfigStoreIds);
        var devUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.ConfigStore, devConfigStoreIds);
        var prodUserAccess = await LoadUserAccessByResourceAsync(ResourceTypeEnum.ConfigStore, prodConfigStoreIds, ignoreQueryFilters: true);

        var newConfigStores = new List<ConfigStore>();
        var pendingFlowAccesses = new List<ResourceFlowAccess>();
        var pendingUserAccesses = new List<ResourceUserAccess>();

        foreach (var name in distinctNames)
        {
            if (!devConfigStores.TryGetValue(name, out var devConfigStore))
            {
                missing.Add($"key store '{name}'");
                continue;
            }

            var prodConfigStore = prodConfigStores.FirstOrDefault(w =>
                string.Equals(w.Name, devConfigStore.Name, StringComparison.OrdinalIgnoreCase) &&
                w.SpaceId == devConfigStore.SpaceId);
            if (prodConfigStore == null)
            {
                prodConfigStore = new ConfigStore
                {
                    Id = Guid.NewGuid(),
                    Name = devConfigStore.Name,
                    Description = devConfigStore.Description,
                    Type = devConfigStore.Type,
                    Value = devConfigStore.Value,
                    IsEncrypted = devConfigStore.IsEncrypted,
                    AccessLevel = devConfigStore.AccessLevel,
                    IsTenantWideAccess = devConfigStore.IsTenantWideAccess,
                    IsResourceAccessRestricted = devConfigStore.IsResourceAccessRestricted,
                    SpaceId = devConfigStore.SpaceId,
                    EnvType = ConfigureEnvironmentType.Prod,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId,
                };
                newConfigStores.Add(prodConfigStore);
                StageCloneOwner(prodConfigStore.Id, ResourceTypeEnum.ConfigStore, pendingUserAccesses);
            }
            // IMPORTANT NOTE: Sync is add-only: a restriction is never lifted from Dev, and Prod rows set directly by an OM are kept.
            else if (devConfigStore.IsResourceAccessRestricted && !prodConfigStore.IsResourceAccessRestricted)
            {
                prodConfigStore.IsResourceAccessRestricted = true;
                _unitOfWork.ConfigStoreRepo.Update(prodConfigStore);
            }

            StageFlowAccessSync(
                devConfigStore.Id,
                prodConfigStore.Id,
                ResourceTypeEnum.ConfigStore,
                devFlowAccess,
                prodFlowAccess,
                pendingFlowAccesses);
            StageUserAccessSync(
                devConfigStore.Id,
                prodConfigStore.Id,
                ResourceTypeEnum.ConfigStore,
                devUserAccess,
                prodUserAccess,
                pendingUserAccesses);
        }

        if (newConfigStores.Count > 0)
        {
            await _unitOfWork.ConfigStoreRepo.InsertAsync(newConfigStores);
        }
        if (pendingFlowAccesses.Count > 0)
        {
            await _unitOfWork.ResourceFlowAccessRepo.InsertAsync(pendingFlowAccesses);
        }
        if (pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.ResourceUserAccessRepo.InsertAsync(pendingUserAccesses);
        }
        if (newConfigStores.Count > 0 || pendingFlowAccesses.Count > 0 || pendingUserAccesses.Count > 0)
        {
            await _unitOfWork.SaveAsync();
        }

        return missing;
    }

    private async Task<Dictionary<Guid, List<ResourceFlowAccess>>> LoadFlowAccessByResourceAsync(
        ResourceTypeEnum resourceType,
        IReadOnlyCollection<Guid> resourceIds)
    {
        var ids = resourceIds.Distinct().ToList();
        if (ids.Count == 0)
        {
            return new Dictionary<Guid, List<ResourceFlowAccess>>();
        }

        var rows = await _unitOfWork.ResourceFlowAccessRepo
            .GetByConditionAsync(w => w.ResourceType == resourceType && ids.Contains(w.ResourceId))
            .ToListAsync();
        return rows
            .GroupBy(w => w.ResourceId)
            .ToDictionary(g => g.Key, g => g.ToList());
    }

    private async Task<Dictionary<Guid, List<ResourceUserAccess>>> LoadUserAccessByResourceAsync(
        ResourceTypeEnum resourceType,
        IReadOnlyCollection<Guid> resourceIds,
        bool ignoreQueryFilters = false)
    {
        var ids = resourceIds.Distinct().ToList();
        if (ids.Count == 0)
        {
            return new Dictionary<Guid, List<ResourceUserAccess>>();
        }

        var query = _unitOfWork.ResourceUserAccessRepo
            .GetByConditionAsync(w => w.ResourceType == resourceType && ids.Contains(w.ResourceId));
        if (ignoreQueryFilters)
        {
            query = query.IgnoreQueryFilters();
        }

        var rows = await query.ToListAsync();
        return rows
            .GroupBy(w => w.ResourceId)
            .ToDictionary(g => g.Key, g => g.ToList());
    }

    private void StageFlowAccessSync(
        Guid devResourceId,
        Guid prodResourceId,
        ResourceTypeEnum resourceType,
        IReadOnlyDictionary<Guid, List<ResourceFlowAccess>> sourceByResourceId,
        IReadOnlyDictionary<Guid, List<ResourceFlowAccess>> existingByResourceId,
        List<ResourceFlowAccess> pendingFlowAccesses)
    {
        if (!sourceByResourceId.TryGetValue(devResourceId, out var sourceFlowAccesses) || sourceFlowAccesses.Count == 0)
        {
            return;
        }

        var existingFlowIds = existingByResourceId.TryGetValue(prodResourceId, out var existing)
            ? existing.Select(w => w.FlowId).ToHashSet()
            : new HashSet<Guid>();

        pendingFlowAccesses.AddRange(sourceFlowAccesses
            .Where(w => !existingFlowIds.Contains(w.FlowId) &&
                        !pendingFlowAccesses.Any(p => p.ResourceId == prodResourceId && p.FlowId == w.FlowId))
            .Select(w => new ResourceFlowAccess
            {
                TenantId = w.TenantId,
                ResourceType = resourceType,
                ResourceId = prodResourceId,
                FlowId = w.FlowId,
                CreatedByUserId = _userId
            }));
    }

    private void StageUserAccessSync(
        Guid devResourceId,
        Guid prodResourceId,
        ResourceTypeEnum resourceType,
        IReadOnlyDictionary<Guid, List<ResourceUserAccess>> sourceByResourceId,
        IReadOnlyDictionary<Guid, List<ResourceUserAccess>> existingByResourceId,
        List<ResourceUserAccess> pendingUserAccesses)
    {
        if (!sourceByResourceId.TryGetValue(devResourceId, out var sourceAccesses) || sourceAccesses.Count == 0)
        {
            return;
        }

        var existingUserIds = existingByResourceId.TryGetValue(prodResourceId, out var existing)
            ? existing.Select(w => w.UserId).ToHashSet()
            : new HashSet<Guid>();

        pendingUserAccesses.AddRange(sourceAccesses
            .Where(w => !existingUserIds.Contains(w.UserId) &&
                        !pendingUserAccesses.Any(p => p.ResourceId == prodResourceId && p.UserId == w.UserId))
            .Select(w => new ResourceUserAccess
            {
                TenantId = w.TenantId,
                ResourceType = resourceType,
                ResourceId = prodResourceId,
                UserId = w.UserId,
                // IMPORTANT NOTE: the publisher already owns the clone, so a copied Dev Owner cannot stay an Owner.
                AccessLevel = w.AccessLevel == ResourceAccessTypeEnum.Owner
                    ? ResourceAccessTypeEnum.FullAccess
                    : w.AccessLevel
            }));
    }

    private void StageCloneOwner(Guid resourceId, ResourceTypeEnum resourceType, List<ResourceUserAccess> pendingUserAccesses)
    {
        pendingUserAccesses.Add(new ResourceUserAccess
        {
            TenantId = _currentTenantService.CurrentTenantId,
            ResourceType = resourceType,
            ResourceId = resourceId,
            UserId = _userId,
            AccessLevel = ResourceAccessTypeEnum.Owner
        });
    }

    private async Task AcquirePublishLockAsync(CancellationToken cancellationToken)
    {
        var lockKey = BuildProdCloneLockKey("publish", "tenant", null);
        var deadline = DateTimeOffset.UtcNow.Add(PublishLockWait);
        while (!await _unitOfWork.TryAcquireAdvisoryLockAsync(lockKey, cancellationToken))
        {
            if (DateTimeOffset.UtcNow >= deadline)
            {
                throw new InvalidOperationException(
                    "Cannot publish: another publish is already running for this workspace. Try again in a moment.");
            }

            await Task.Delay(250, cancellationToken);
        }
    }

    private Task AcquireProdCloneLockAsync(string resourceType, string name, Guid? sourceSpaceId)
    {
        return _unitOfWork.AcquireAdvisoryLockAsync(BuildProdCloneLockKey(resourceType, name, sourceSpaceId));
    }

    private string BuildProdCloneLockKey(string resourceType, string name, Guid? sourceSpaceId)
    {
        // IMPORTANT NOTE: lock on the source resource's space, not the request space, so two spaces
        // that reference the same Central resource take the same lock.
        var space = sourceSpaceId.HasValue ? sourceSpaceId.Value.ToString("N") : "central";
        return $"prod-clone:{_currentTenantService.CurrentTenantId:N}:{space}:{resourceType}:{name.Trim().ToUpperInvariant()}";
    }
}
