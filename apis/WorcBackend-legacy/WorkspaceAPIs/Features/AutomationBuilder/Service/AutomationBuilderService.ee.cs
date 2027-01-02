namespace WorkspaceAPIs.Services;

public class AutomationBuilderService : IAutomationBuilderService
{
    private const int MaxNameAttempts = 50;
    private const int MaxLookups = 50;

    private readonly ILogger<AutomationBuilderService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly IFlowsTableService _flowsTableService;
    private readonly IFlowVersionHistoryService _flowVersionHistoryService;
    private readonly IVaultCredentialService _vaultCredentialService;
    private readonly IResourceFlowAccessService _resourceFlowAccessService;
    private readonly ICollaborationStore _collaborationStore;
    private readonly AutomationConnectorCatalog _connectors;
    private readonly EnvironmentConfig _environmentConfig;
    private readonly Guid _userId;
    private readonly string _userHolderId;
    private readonly bool _isDeveloper;

    public AutomationBuilderService(
        ILogger<AutomationBuilderService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        IResourceUserAccessService resourceUserAccessService,
        IFlowsTableService flowsTableService,
        IFlowVersionHistoryService flowVersionHistoryService,
        IVaultCredentialService vaultCredentialService,
        IResourceFlowAccessService resourceFlowAccessService,
        ICollaborationStore collaborationStore,
        AutomationConnectorCatalog connectors,
        EnvironmentConfig environmentConfig)
    {
        var user = httpContextAccessor.HttpContext?.User;
        _userId = Guid.Parse(user?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        // IMPORTANT NOTE: collaboration locks are held by email, as in FlowBuilderService.
        _userHolderId = user?.FindFirstValue("email") ?? user?.FindFirstValue("uname") ?? _userId.ToString();
        _isDeveloper = user?.IsInRole(CustomRolesEnum.TD.ToString()) == true;
        _logger = logger;
        _unitOfWork = unitOfWork;
        _resourceUserAccessService = resourceUserAccessService;
        _flowsTableService = flowsTableService;
        _flowVersionHistoryService = flowVersionHistoryService;
        _vaultCredentialService = vaultCredentialService;
        _resourceFlowAccessService = resourceFlowAccessService;
        _collaborationStore = collaborationStore;
        _connectors = connectors;
        _environmentConfig = environmentConfig;
    }

    public ServiceResponse<IReadOnlyList<AutomationStepDefinition>> GetStepTypes()
    {
        if (_environmentConfig.IsCommunityDeployment)
            return NotInCommunity<IReadOnlyList<AutomationStepDefinition>>();

        var steps = AutomationStepCatalog.All.Select(ForChat).ToList();
        return ServiceResponse<IReadOnlyList<AutomationStepDefinition>>.Create("Steps retrieved.", 200, steps);
    }

    public ServiceResponse<IReadOnlyList<AutomationConnectorAction>> SearchActions(string? search)
    {
        if (_environmentConfig.IsCommunityDeployment)
            return NotInCommunity<IReadOnlyList<AutomationConnectorAction>>();

        return ServiceResponse<IReadOnlyList<AutomationConnectorAction>>.Create(
            "Actions retrieved.", 200, _connectors.Search(search));
    }

    public ServiceResponse<AutomationStepDefinition> GetAction(string? name)
    {
        if (_environmentConfig.IsCommunityDeployment)
            return NotInCommunity<AutomationStepDefinition>();

        return _connectors.Find(name) is { } action
            ? ServiceResponse<AutomationStepDefinition>.Create("Action retrieved.", 200, ForChat(action))
            : ServiceResponse<AutomationStepDefinition>.Create("There is no such action.", 404);
    }

    public ServiceResponse<AutomationBuildAvailabilityDto> GetAvailability()
    {
        var reason = AutomationBuildRules.Refusal(_environmentConfig.IsCommunityDeployment, _isDeveloper);
        return ServiceResponse<AutomationBuildAvailabilityDto>.Create(
            "Availability retrieved.",
            200,
            new AutomationBuildAvailabilityDto(reason == null, reason, AutomationBuildRules.Models));
    }

    public async Task<ServiceResponse<AutomationChangeDto>> GetSetupAsync(Guid automationId)
    {
        var response = ServiceResponse<AutomationChangeDto>.Create("Failed to read the automation.", 500);

        try
        {
            var (flow, version, _, error) = await FindEditableAsync(automationId);
            if (error != null)
                return response.Update(error.Value.Message, error.Value.StatusCode);

            var editor = new AutomationEditor(
                ContentOf(version!), await LoadResourcesAsync(Array.Empty<JsonNode>(), version!, flow!));

            return response.Update("Automation retrieved.", 200, new AutomationChangeDto
            {
                AutomationId = flow!.Id,
                VersionId = version!.Id,
                VersionNumber = version.VersionNumber,
                Name = flow.Name,
                Revision = RevisionOf(version),
                StillToSetUp = editor.StillToSetUp(everyStep: true),
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to list what automation {AutomationId} still needs", automationId);
            return response;
        }
    }

    public async Task<ServiceResponse<AutomationDescriptionDto>> DescribeAsync(Guid automationId)
    {
        var response = ServiceResponse<AutomationDescriptionDto>.Create("Failed to read the automation.", 500);

        try
        {
            var (flow, version, _, error) = await FindEditableAsync(automationId);
            if (error != null)
                return response.Update(error.Value.Message, error.Value.StatusCode);

            var editor = new AutomationEditor(
                ContentOf(version!), await LoadResourcesAsync(Array.Empty<JsonNode>(), version!, flow!));
            if (editor.Problems.Count > 0)
                return response.Update(string.Join(" ", editor.Problems), 400);

            return response.Update("Automation retrieved.", 200, new AutomationDescriptionDto
            {
                AutomationId = flow!.Id,
                VersionId = version!.Id,
                VersionNumber = version.VersionNumber,
                Name = flow.Name,
                IsPublished = version.IsPublished,
                Revision = RevisionOf(version),
                Inputs = editor.DescribeInputs(),
                Steps = editor.Describe(),
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to describe automation {AutomationId}", automationId);
            return response;
        }
    }

    public async Task<ServiceResponse<AutomationChangeDto>> CreateAsync(AutomationPlanDto plan)
    {
        var response = ServiceResponse<AutomationChangeDto>.Create("Failed to create the automation.", 500);

        try
        {
            if (_environmentConfig.IsCommunityDeployment)
                return NotInCommunity<AutomationChangeDto>();

            if (!_isDeveloper)
                return response.Update(AutomationBuildRules.DeveloperRefusal, 403);

            if (plan.BuildKey is { } builtKey && await FindBuiltAsync(builtKey) is { } built)
                return built;

            var requested = System.Text.Json.JsonSerializer.SerializeToNode(plan)!;
            var editor = new AutomationEditor(null, await LoadResourcesAsync(new[] { requested }, null, null));
            editor.Build(plan);
            if (editor.Problems.Count > 0)
                return response.Update(Refusal(editor), 400);

            var (flowId, name, error) = await InsertFlowAsync(plan);
            if (error != null)
                return response.Update(error.Value.Message, error.Value.StatusCode);

            FlowVersion version;
            try
            {
                // IMPORTANT NOTE: tracked, because inserting the flow left this version in the change tracker.
                version = await _unitOfWork.FlowVersionRepo
                    .GetByConditionAsync(v => v.FlowId == flowId)
                    .AsTracking()
                    .SingleAsync();
                Apply(version, editor.Content);
                if (plan.BuildKey is { } key)
                    await MarkBuiltAsync(flowId, key);

                await _flowVersionHistoryService.SaveWithRestorePointAsync(version, null, isNewDraft: false);
            }
            catch (Exception ex)
            {
                await DiscardFlowAsync(flowId);
                if (ex is DbUpdateException && plan.BuildKey is { } taken && await FindBuiltAsync(taken) is { } winner)
                    return winner;

                throw;
            }

            return response.Update("Automation created.", 200, new AutomationChangeDto
            {
                AutomationId = flowId,
                VersionId = version.Id,
                VersionNumber = version.VersionNumber,
                Name = name,
                Revision = RevisionOf(version),
                StillToSetUp = editor.StillToSetUp(),
            });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to create an automation from a plan");
            return response;
        }
    }

    public async Task<ServiceResponse<AutomationChangeDto>> EditAsync(Guid automationId, AutomationEditDto edit)
    {
        var response = ServiceResponse<AutomationChangeDto>.Create("Failed to change the automation.", 500);

        try
        {
            var (flow, version, latestNumber, error) = await FindEditableAsync(automationId);
            if (error != null)
                return response.Update(error.Value.Message, error.Value.StatusCode);

            if (edit.Revision != RevisionOf(version!))
                return response.Update(ChangedSinceRead, 409);

            if (edit.Operations.Count == 0 && edit.Inputs is not { Count: > 0 })
                return response.Update("There is nothing to change.", 400);

            var requested = System.Text.Json.JsonSerializer.SerializeToNode(edit)!;
            var editor = new AutomationEditor(
                ContentOf(version!), await LoadResourcesAsync(new[] { requested }, version!, flow!));
            editor.Apply(edit);
            if (editor.Problems.Count > 0)
                return response.Update(Refusal(editor), 400);

            if (await AssignPickedCredentialsAsync(flow!.Id, editor.PickedCredentials) is { } credentialError)
                return credentialError;

            return await SaveChangeAsync(
                flow!, version!, latestNumber, editor.Content, editor.Moved, editor.StillToSetUp());
        }
        catch (DbUpdateConcurrencyException)
        {
            return response.Update(ChangedSinceRead, 409);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to edit automation {AutomationId}", automationId);
            return response;
        }
    }

    public async Task<ServiceResponse<AutomationChangeDto>> RestoreAsync(
        Guid automationId,
        AutomationRestoreDto restore)
    {
        var response = ServiceResponse<AutomationChangeDto>.Create("Failed to undo the change.", 500);

        try
        {
            var (flow, version, latestNumber, error) = await FindEditableAsync(automationId);
            if (error != null)
                return response.Update(error.Value.Message, error.Value.StatusCode);

            if (restore.Revision != RevisionOf(version!))
                return response.Update(ChangedSinceRead, 409);

            var point = await _unitOfWork.FlowVersionHistoryRepo
                .GetByConditionAsync(h => h.Id == restore.RestorePointId
                    && h.IsRestorePoint
                    && h.FlowVersion!.FlowId == automationId)
                .SingleOrDefaultAsync();
            if (point == null)
                return response.Update("There is no such restore point for this automation.", 404);

            var content = new AutomationContent(
                point.ReactFlowObject, point.FlowVariablesObject, point.InputOutputObject);
            return await SaveChangeAsync(flow!, version!, latestNumber, content, new HashSet<string>(), []);
        }
        catch (DbUpdateConcurrencyException)
        {
            return response.Update(ChangedSinceRead, 409);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to restore automation {AutomationId}", automationId);
            return response;
        }
    }

    private const string ChangedSinceRead =
        "The automation changed since it was read. Read it again before changing it.";

    // IMPORTANT NOTE: a restricted credential is hidden from a flow it is not assigned to, so picking one
    // here also grants it to this automation, as the person picking it can already edit the credential.
    private async Task<ServiceResponse<AutomationChangeDto>?> AssignPickedCredentialsAsync(
        Guid flowId,
        IReadOnlySet<string> credentials)
    {
        foreach (var name in credentials)
        {
            var found = await _vaultCredentialService.GetVaultCredentialByNameAsync(name);
            if (found.StatusCode != 200 || found.Data is not { IsResourceAccessRestricted: true } credential)
                continue;

            var assigned = await _resourceFlowAccessService.GetAssignedFlowIdsAsync(
                ResourceTypeEnum.VaultCredential, [credential.Id]);
            var current = assigned.TryGetValue(credential.Id, out var ids) ? ids : new HashSet<Guid>();
            if (current.Contains(flowId))
                continue;

            var assignment = await _resourceFlowAccessService.AssignFlowsAsync(
                ResourceTypeEnum.VaultCredential, credential.Id, current.Append(flowId).ToList());
            if (assignment.StatusCode != 200)
            {
                return ServiceResponse<AutomationChangeDto>.Create(
                    $"Couldn't use credential '{name}': {assignment.Message}",
                    assignment.StatusCode);
            }
        }

        return null;
    }

    private async Task<ServiceResponse<AutomationChangeDto>> SaveChangeAsync(
        Flow flow,
        FlowVersion version,
        int latestNumber,
        AutomationContent content,
        IReadOnlySet<string> moved,
        List<AutomationSetupItemDto> stillToSetUp)
    {
        var createsDraft = version.IsPublished;

        if (!createsDraft)
        {
            var altered = AutomationCanvas.Altered(version.ReactFlowObject, content.ReactFlowObject);
            altered.UnionWith(moved);
            var holder = (await _collaborationStore.GetLocksForFlowAsync(version.Id))
                .FirstOrDefault(held => held.HolderUserId != _userHolderId
                    && (held.TargetType == LockTargetType.FlowAction || altered.Contains(held.TargetId)));
            if (holder != null)
            {
                return ServiceResponse<AutomationChangeDto>.Create(
                    $"{holder.HolderDisplayName ?? "Someone else"} is editing a step this would change. "
                    + "Wait for them to finish.", 409);
            }
        }

        var replaced = new FlowVersionHistory
        {
            ReactFlowObject = version.ReactFlowObject,
            FlowVariablesObject = version.FlowVariablesObject,
            InputOutputObject = version.InputOutputObject,
        };

        var target = createsDraft
            ? new FlowVersion
            {
                Id = Guid.NewGuid(),
                FlowId = flow.Id,
                SpaceId = version.SpaceId,
                VersionNumber = latestNumber + 1,
                Settings = version.Settings,
                SupportedPlatform = version.SupportedPlatform,
                CreatedByUserId = _userId,
            }
            : version;
        Apply(target, content);

        var restorePointId = await _flowVersionHistoryService.SaveWithRestorePointAsync(
            target, replaced, createsDraft);

        return ServiceResponse<AutomationChangeDto>.Create("Automation saved.", 200, new AutomationChangeDto
        {
            AutomationId = flow.Id,
            VersionId = target.Id,
            VersionNumber = target.VersionNumber,
            Name = flow.Name,
            CreatedDraft = createsDraft,
            Revision = RevisionOf(target),
            RestorePointId = restorePointId,
            StillToSetUp = stillToSetUp,
        });
    }

    private async Task<(Flow? Flow, FlowVersion? Version, int LatestNumber, (string Message, int StatusCode)? Error)>
        FindEditableAsync(Guid automationId)
    {
        if (_environmentConfig.IsCommunityDeployment)
            return (null, null, 0, ("Building automations from chat needs a Commercial or Enterprise edition.", 403));

        var flow = await _unitOfWork.FlowRepo
            .GetByConditionAsync(f => f.Id == automationId)
            .SingleOrDefaultAsync();
        if (flow == null || flow.Type != FlowTypesEnum.Agent)
            return (null, null, 0, ("Automation not found.", 404));

        // IMPORTANT NOTE: tenant-wide access grants View only, and GetResourceAccessAsync returns success
        // for it whatever levels are asked, so it is not passed here.
        var (canEdit, _) = await _resourceUserAccessService.GetResourceAccessAsync(
            _userId,
            flow.Id,
            ResourceTypeEnum.Flow,
            flow.CreatedByUserId,
            false,
            ResourceAccessTypeEnum.Owner,
            ResourceAccessTypeEnum.Edit);
        if (!canEdit)
            return (null, null, 0, ("You do not have permission to edit this automation.", 403));

        var versions = _unitOfWork.FlowVersionRepo.GetByConditionAsync(v => v.FlowId == flow.Id);
        var version = await versions
            .Where(v => !v.IsArchived)
            .OrderByDescending(v => v.VersionNumber)
            .FirstOrDefaultAsync();
        if (version == null)
            return (null, null, 0, ("Automation not found.", 404));

        return (flow, version, await versions.MaxAsync(v => v.VersionNumber), null);
    }

    private async Task<(Guid FlowId, string Name, (string Message, int StatusCode)? Error)> InsertFlowAsync(
        AutomationPlanDto plan)
    {
        var baseName = plan.Name.Trim();

        for (var number = 1; number <= MaxNameAttempts; number++)
        {
            var name = number == 1 ? baseName : $"{baseName} {number}";
            var inserted = await _flowsTableService.InsertFlowAsync(new FlowsTableDto
            {
                Type = FlowTypesEnum.Agent,
                Name = name,
                Description = plan.Description,
            });

            if (inserted.StatusCode == 200 && inserted.Data != null)
                return (inserted.Data.Id, name, null);

            if (inserted.StatusCode != 409)
                return (Guid.Empty, name, (inserted.Message ?? "Failed to create the automation.", inserted.StatusCode));
        }

        return (Guid.Empty, baseName, ($"Too many automations are already named '{baseName}'.", 409));
    }

    // IMPORTANT NOTE: saved with the steps, so a key never points at an empty automation.
    private async Task MarkBuiltAsync(Guid flowId, string buildKey)
    {
        var flow = await _unitOfWork.FlowRepo
            .GetByConditionAsync(f => f.Id == flowId)
            .AsTracking()
            .SingleAsync();
        flow.BuildKey = buildKey;
    }

    private async Task<ServiceResponse<AutomationChangeDto>?> FindBuiltAsync(string buildKey)
    {
        var flowId = await _unitOfWork.FlowRepo
            .GetByConditionAsync(f => f.BuildKey == buildKey && f.CreatedByUserId == _userId)
            .Select(f => (Guid?)f.Id)
            .SingleOrDefaultAsync();
        if (flowId == null)
            return null;

        var found = await GetSetupAsync(flowId.Value);
        if (found.Data != null)
            found.Data.AlreadyBuilt = true;

        return found;
    }

    private async Task DiscardFlowAsync(Guid flowId)
    {
        // IMPORTANT NOTE: the insert left these rows tracked, and deleting loads second copies of them, which
        // the context refuses. An automation that stays would keep the name.
        var accesses = await _unitOfWork.ResourceUserAccessRepo
            .GetByConditionAsync(a => a.ResourceId == flowId).AsTracking().ToListAsync();
        accesses.ForEach(_unitOfWork.ResourceUserAccessRepo.Detach);
        var users = await _unitOfWork.FlowUserRepo
            .GetByConditionAsync(u => u.FlowId == flowId).AsTracking().ToListAsync();
        users.ForEach(_unitOfWork.FlowUserRepo.Detach);
        var versions = await _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(v => v.FlowId == flowId).AsTracking().ToListAsync();
        versions.ForEach(_unitOfWork.FlowVersionRepo.Detach);
        var flows = await _unitOfWork.FlowRepo
            .GetByConditionAsync(f => f.Id == flowId).AsTracking().ToListAsync();
        flows.ForEach(_unitOfWork.FlowRepo.Detach);

        var deleted = await _flowsTableService.DeleteFlowAsync(flowId);
        if (deleted.StatusCode != 200)
            _logger.LogError("Could not remove the automation {FlowId} left by a failed create", flowId);
    }

    private async Task<AutomationResources> LoadResourcesAsync(
        IReadOnlyList<JsonNode> requested,
        FlowVersion? version,
        Flow? editing)
    {
        var canvas = string.IsNullOrWhiteSpace(version?.ReactFlowObject)
            ? null
            : JsonNode.Parse(version.ReactFlowObject);
        var names = requested.SelectMany(node => Values(node, IsCredentialSetting))
            .Concat(Values(canvas, key => key == "credential_name"));

        var credentials = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var name in names.Distinct().Take(MaxLookups))
        {
            var found = await _vaultCredentialService.GetVaultCredentialByNameAsync(name);
            if (found.StatusCode == 200 && found.Data != null)
                credentials[name] = found.Data.Type.ToString();
        }

        var wanted = requested.SelectMany(node => Values(node, key => key == "Automation"))
            .Concat(Values(canvas, key => key == "flowId"));

        var automations = new Dictionary<Guid, AutomationCallTarget>();
        foreach (var value in wanted.Distinct().Take(MaxLookups))
        {
            if (Guid.TryParse(value, out var flowId)
                && flowId != editing?.Id
                && await FindCallTargetAsync(flowId) is { } target)
            {
                automations[flowId] = target;
            }
        }

        return new AutomationResources(_connectors.Find, credentials, automations);
    }

    private async Task<AutomationCallTarget?> FindCallTargetAsync(Guid flowId)
    {
        var flow = await _unitOfWork.FlowRepo
            .GetByConditionAsync(f => f.Id == flowId && f.Type == FlowTypesEnum.Agent)
            .SingleOrDefaultAsync();
        if (flow == null)
            return null;

        var (canUse, _) = await _resourceUserAccessService.GetResourceAccessAsync(
            _userId,
            flow.Id,
            ResourceTypeEnum.Flow,
            flow.CreatedByUserId,
            flow.IsTenantWideAccess,
            ResourceAccessTypeEnum.Owner,
            ResourceAccessTypeEnum.Edit,
            ResourceAccessTypeEnum.View);
        if (!canUse)
            return null;

        var version = await _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(v => v.FlowId == flowId && !v.IsArchived)
            .OrderByDescending(v => v.IsPublished)
            .ThenByDescending(v => v.VersionNumber)
            .FirstOrDefaultAsync();
        if (version == null)
            return null;

        var inputs = (JsonNode.Parse(string.IsNullOrWhiteSpace(version.InputOutputObject)
                ? "[]"
                : version.InputOutputObject) as JsonArray ?? [])
            .Where(entry => entry?["direction"]?.ToString() == "Input")
            .ToList();

        return new AutomationCallTarget(
            flow.Id,
            version.Id,
            flow.Name,
            version.VersionNumber,
            inputs.Select(Name).ToList(),
            inputs.Where(entry => entry!["required"]?.ToString() == "true").Select(Name).ToList());

        static string Name(JsonNode? entry) => entry!["name"]?.ToString() ?? "";
    }

    private static bool IsCredentialSetting(string key) =>
        key == "CredentialName" || key.StartsWith("__CredentialName__", StringComparison.Ordinal);

    private static IEnumerable<string> Values(JsonNode? node, Func<string, bool> wanted) => node switch
    {
        JsonObject o => o.SelectMany(property =>
            wanted(property.Key) && property.Value?.GetValueKind() == JsonValueKind.String
                ? [property.Value.GetValue<string>()]
                : Values(property.Value, wanted)),
        JsonArray a => a.SelectMany(item => Values(item, wanted)),
        _ => [],
    };

    private static AutomationStepDefinition ForChat(AutomationStepDefinition step) => step with
    {
        Settings = step.Settings
            .Where(setting => setting.Kind is not (AutomationSettingKind.Secret or AutomationSettingKind.StudioOnly))
            .ToList(),
    };

    private static AutomationContent ContentOf(FlowVersion version) =>
        new(version.ReactFlowObject, version.FlowVariablesObject, version.InputOutputObject);

    private static void Apply(FlowVersion version, AutomationContent content)
    {
        version.ReactFlowObject = content.ReactFlowObject;
        version.FlowVariablesObject = content.FlowVariablesObject;
        version.InputOutputObject = content.InputOutputObject;
        version.SupportedPlatform ??= "cloud";
    }

    private static string RevisionOf(FlowVersion version) => $"{version.Id:N}.{version.Version}";

    private static string Refusal(AutomationEditor editor) =>
        "Nothing was saved. " + string.Join(" ", editor.Problems.Distinct());

    private static ServiceResponse<T> NotInCommunity<T>() =>
        ServiceResponse<T>.Create("Building automations from chat needs a Commercial or Enterprise edition.", 403);
}
