using WorkspaceAPIs.Features.CloudConnectors.Camel.Services;
using WorkspaceAPIs.Features.Corsair;
using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Services;

/// <summary>
/// Reads and mutates the per-user connector catalog and resolves the tools one
/// Home chat turn may call. Every read re-checks the platform, tenant, space and
/// credential rules, so a browser-supplied id can only select a tool the user
/// already has.
/// </summary>
public class UserToolService : IUserToolService
{
    private const string AutoApproval = "auto";
    private const string HumanApproval = "human";
    private const string BlockedApproval = "blocked";
    private const int MaxLandingConnectorIds = 50;

    private static readonly JsonSerializerOptions ActionJsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        PropertyNameCaseInsensitive = true,
    };

    private readonly IUnitOfWork _unitOfWork;
    private readonly ILogger<UserToolService> _logger;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly IPlatformToolTenantService _platformToolTenantService;
    private readonly CorsairConfigRepository _corsairConfigRepository;
    private readonly CorsairIntegrationCatalogRepository _corsairIntegrationCatalogRepository;
    private readonly CamelConnectorCatalogRepository _camelConnectorCatalogRepository;

    public UserToolService(
        IUnitOfWork unitOfWork,
        ILogger<UserToolService> logger,
        ICurrentTenantService currentTenantService,
        IResourceUserAccessService resourceUserAccessService,
        IPlatformToolTenantService platformToolTenantService,
        CorsairConfigRepository corsairConfigRepository,
        CorsairIntegrationCatalogRepository corsairIntegrationCatalogRepository,
        CamelConnectorCatalogRepository camelConnectorCatalogRepository)
    {
        _unitOfWork = unitOfWork;
        _logger = logger;
        _currentTenantService = currentTenantService;
        _resourceUserAccessService = resourceUserAccessService;
        _platformToolTenantService = platformToolTenantService;
        _corsairConfigRepository = corsairConfigRepository;
        _corsairIntegrationCatalogRepository = corsairIntegrationCatalogRepository;
        _camelConnectorCatalogRepository = camelConnectorCatalogRepository;
    }

    public async Task<ServiceResponse<IEnumerable<ConnectorToolDto>>> GetConnectorsAsync(bool addedOnly = false)
    {
        var serviceResponse = ServiceResponse<IEnumerable<ConnectorToolDto>>.Create(
            "Failed to fetch connectors.",
            500);

        try
        {
            await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();

            var userId = _currentTenantService.CurrentUserId;
            var iconLookup = BuildIconLookup();
            var entries = await _unitOfWork.User_ToolRepo
                .GetByConditionAsync(w => w.UserId == userId)
                .ToListAsync();
            var platformTargets = await LoadUsablePlatformTargetsAsync();
            var customTargets = await LoadUsableCustomTargetsAsync();
            var targetByEntryId = BuildTargetByEntryId(entries, platformTargets, customTargets);
            var credentials = await LoadUsableCredentialsAsync(entries, targetByEntryId);
            var configuredTenantOAuthTypes = await LoadConfiguredTenantOAuthTypesAsync();

            var connectors = new List<ConnectorToolDto>();
            if (addedOnly)
            {
                foreach (var entry in entries.Where(w => w.IsActive))
                {
                    if (targetByEntryId.TryGetValue(entry.Id, out var target))
                    {
                        connectors.Add(BuildConnector(target, entry, credentials, iconLookup, configuredTenantOAuthTypes));
                    }
                }
            }
            else
            {
                var platformEntries = entries
                    .Where(w => w.PlatformToolId is not null)
                    .GroupBy(w => w.PlatformToolId!.Value)
                    .ToDictionary(group => group.Key, group => group.First());
                var customEntries = entries
                    .Where(w => w.ToolId is not null)
                    .GroupBy(w => w.ToolId!.Value)
                    .ToDictionary(group => group.Key, group => group.First());

                foreach (var target in platformTargets)
                {
                    platformEntries.TryGetValue(target.Id, out var entry);
                    connectors.Add(BuildConnector(target, entry, credentials, iconLookup, configuredTenantOAuthTypes));
                }

                foreach (var target in customTargets)
                {
                    customEntries.TryGetValue(target.Id, out var entry);
                    connectors.Add(BuildConnector(target, entry, credentials, iconLookup, configuredTenantOAuthTypes));
                }
            }

            return serviceResponse.Update(
                "Connectors retrieved successfully.",
                200,
                connectors.OrderBy(o => o.Name).ToList());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch connectors.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ConnectorToolDto>> AddConnectorAsync(AddConnectorDto addConnectorDto)
    {
        var serviceResponse = ServiceResponse<ConnectorToolDto>.Create("Failed to add connector.", 500);

        try
        {
            var hasPlatformTool = addConnectorDto.PlatformToolId is { } platformToolId && platformToolId != Guid.Empty;
            var hasCustomTool = addConnectorDto.ToolId is { } toolId && toolId != Guid.Empty;
            if (hasPlatformTool == hasCustomTool)
            {
                return serviceResponse.Update("Provide exactly one tool to add.", 400);
            }

            ConnectorTarget? target;
            if (hasPlatformTool)
            {
                target = await LoadUsablePlatformTargetAsync(addConnectorDto.PlatformToolId!.Value);
            }
            else
            {
                target = await LoadUsableCustomTargetAsync(addConnectorDto.ToolId!.Value);
            }

            if (target is null)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            var userId = _currentTenantService.CurrentUserId;
            var entry = await _unitOfWork.User_ToolRepo
                .GetByConditionAsync(w =>
                    w.UserId == userId &&
                    (hasPlatformTool ? w.PlatformToolId == addConnectorDto.PlatformToolId : w.ToolId == addConnectorDto.ToolId))
                .FirstOrDefaultAsync();

            if (entry is null)
            {
                entry = new User_Tool
                {
                    Id = Guid.NewGuid(),
                    UserId = userId,
                    PlatformToolId = addConnectorDto.PlatformToolId,
                    ToolId = addConnectorDto.ToolId,
                    Actions = ToJsonDocument(DefaultActions(target.Operations, target.IsCustom)),
                    IsActive = true,
                    CreatedByUserId = userId,
                    CreatedOn = DateTimeOffset.UtcNow,
                };
                await _unitOfWork.User_ToolRepo.InsertAsync(entry);
            }
            else
            {
                entry.IsActive = true;
                entry.Actions ??= ToJsonDocument(DefaultActions(target.Operations, target.IsCustom));
                _unitOfWork.User_ToolRepo.Update(entry);
            }

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            var credentials = await LoadUsableCredentialsAsync(
                [entry],
                new Dictionary<Guid, ConnectorTarget> { [entry.Id] = target });
            return serviceResponse.Update(
                "Connector added.",
                200,
                BuildConnector(
                    target,
                    entry,
                    credentials,
                    BuildIconLookup(),
                    await LoadConfiguredTenantOAuthTypesAsync()));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to add connector.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<bool>> RemoveConnectorAsync(Guid userToolId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to remove connector.", 500);

        try
        {
            var entry = await GetOwnedEntryAsync(userToolId);
            if (entry is null)
            {
                return serviceResponse.Update("Connector not found.", 404);
            }

            entry.IsActive = false;
            _unitOfWork.User_ToolRepo.Update(entry);

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            return serviceResponse.Update("Connector removed.", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to remove connector {UserToolId}.", userToolId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ConnectorToolDto>> UpdateConnectorActionsAsync(
        Guid userToolId,
        UpdateConnectorActionsDto updateConnectorActionsDto)
    {
        var serviceResponse = ServiceResponse<ConnectorToolDto>.Create("Failed to update connector actions.", 500);

        try
        {
            var entry = await GetOwnedEntryAsync(userToolId);
            if (entry is null)
            {
                return serviceResponse.Update("Connector not found.", 404);
            }

            var target = await LoadTargetAsync(entry);
            if (target is null)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            var actions = NormalizeActions(
                updateConnectorActionsDto.Actions,
                target.Operations,
                target.IsCustom);
            if (actions.Count == 0 || actions.All(action => action.Approval == BlockedApproval))
            {
                return serviceResponse.Update("Select at least one action.", 400);
            }

            entry.Actions = ToJsonDocument(actions);
            _unitOfWork.User_ToolRepo.Update(entry);

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            var credentials = await LoadUsableCredentialsAsync(
                [entry],
                new Dictionary<Guid, ConnectorTarget> { [entry.Id] = target });
            return serviceResponse.Update(
                "Connector actions updated.",
                200,
                BuildConnector(
                    target,
                    entry,
                    credentials,
                    BuildIconLookup(),
                    await LoadConfiguredTenantOAuthTypesAsync()));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to update actions for connector {UserToolId}.", userToolId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ConnectorToolDto>> AttachConnectorCredentialAsync(
        Guid userToolId,
        AttachConnectorCredentialDto attachConnectorCredentialDto)
    {
        var serviceResponse = ServiceResponse<ConnectorToolDto>.Create("Failed to attach credential.", 500);

        try
        {
            var entry = await GetOwnedEntryAsync(userToolId);
            if (entry is null)
            {
                return serviceResponse.Update("Connector not found.", 404);
            }

            var target = await LoadTargetAsync(entry);
            if (target is null)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            if (string.IsNullOrWhiteSpace(target.CredentialType))
            {
                return serviceResponse.Update("This tool does not accept credentials.", 400);
            }

            var accessibleCredentialIds = await GetAccessibleCredentialIdsAsync();
            var credential = await ResolveUsableCredentialAsync(
                attachConnectorCredentialDto.CredentialId,
                target.CredentialType,
                accessibleCredentialIds);
            if (credential is null)
            {
                return serviceResponse.Update("Credential not found or has the wrong type.", 404);
            }

            entry.CredentialId = credential.Id;
            _unitOfWork.User_ToolRepo.Update(entry);

            if (!await _unitOfWork.SaveAsync())
            {
                return serviceResponse;
            }

            return serviceResponse.Update(
                "Credential attached.",
                200,
                BuildConnector(
                    target,
                    entry,
                    new Dictionary<Guid, VaultCredential> { [credential.Id] = credential },
                    BuildIconLookup(),
                    await LoadConfiguredTenantOAuthTypesAsync()));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to attach credential to connector {UserToolId}.", userToolId);
        }

        return serviceResponse;
    }

    public async Task<IReadOnlyList<ResolvedConnectorTool>> ResolveHomeChatConnectorsAsync(
        IEnumerable<Guid>? connectorIds,
        IEnumerable<Guid>? mentionedConnectorIds)
    {
        var mentionedIds = (mentionedConnectorIds ?? [])
            .Where(id => id != Guid.Empty)
            .Distinct()
            .ToList();
        var mentionedIdSet = mentionedIds.ToHashSet();
        var requestedIds = mentionedIds
            .Concat((connectorIds ?? []).Where(id => id != Guid.Empty && !mentionedIdSet.Contains(id)))
            .Take(MaxLandingConnectorIds)
            .ToList();
        if (requestedIds.Count == 0)
        {
            return [];
        }

        var userId = _currentTenantService.CurrentUserId;
        var entries = await _unitOfWork.User_ToolRepo
            .GetByConditionAsync(w =>
                requestedIds.Contains(w.Id) &&
                w.UserId == userId &&
                w.IsActive)
            .ToListAsync();
        if (entries.Count == 0)
        {
            return [];
        }

        var platformTargets = await LoadUsablePlatformTargetsAsync(
            entries.Where(w => w.PlatformToolId is not null).Select(w => w.PlatformToolId!.Value).ToList());
        var customTargets = await LoadUsableCustomTargetsAsync(
            entries.Where(w => w.ToolId is not null).Select(w => w.ToolId!.Value).ToList());
        var targetByEntryId = BuildTargetByEntryId(entries, platformTargets, customTargets);
        var credentials = await LoadUsableCredentialsAsync(entries, targetByEntryId);

        var resolved = new List<ResolvedConnectorTool>();
        foreach (var entry in entries)
        {
            if (!targetByEntryId.TryGetValue(entry.Id, out var target))
            {
                continue;
            }

            VaultCredential? credential = null;
            if (!string.IsNullOrWhiteSpace(target.CredentialType))
            {
                if (entry.CredentialId is not { } credentialId ||
                    !credentials.TryGetValue(credentialId, out credential))
                {
                    continue;
                }
            }

            // IMPORTANT NOTE: blocked actions stay in storage so the catalog
            // remembers them, but they never reach a turn.
            var actions = NormalizeActions(ReadActions(entry.Actions), target.Operations, target.IsCustom)
                .Where(action => action.Approval != BlockedApproval)
                .ToList();
            if (actions.Count == 0)
            {
                continue;
            }

            resolved.Add(new ResolvedConnectorTool
            {
                UserToolId = entry.Id,
                ToolId = target.Id,
                Type = target.Type,
                Name = target.Name,
                Source = target.Type == ComponentTypeEnum.Platform ? "platform" : "custom",
                CredentialId = credential?.Id,
                CredentialName = credential?.Name,
                CredentialType = target.CredentialType,
                IsPersonalCredential = credential?.Scope == VaultCredentialScopeEnum.User,
                IsMentioned = mentionedIdSet.Contains(entry.Id),
                Actions = actions,
            });
        }

        return resolved;
    }

    private async Task<User_Tool?> GetOwnedEntryAsync(Guid userToolId) =>
        await _unitOfWork.User_ToolRepo
            .GetByConditionAsync(w =>
                w.Id == userToolId &&
                w.UserId == _currentTenantService.CurrentUserId)
            .FirstOrDefaultAsync();

    private static Dictionary<Guid, ConnectorTarget> BuildTargetByEntryId(
        IEnumerable<User_Tool> entries,
        IReadOnlyCollection<ConnectorTarget> platformTargets,
        IReadOnlyCollection<ConnectorTarget> customTargets)
    {
        var platformById = platformTargets.ToDictionary(target => target.Id);
        var customById = customTargets.ToDictionary(target => target.Id);
        var targets = new Dictionary<Guid, ConnectorTarget>();
        foreach (var entry in entries)
        {
            if (entry.PlatformToolId is { } platformToolId &&
                platformById.TryGetValue(platformToolId, out var platformTarget))
            {
                targets[entry.Id] = platformTarget;
            }
            else if (entry.ToolId is { } toolId &&
                     customById.TryGetValue(toolId, out var customTarget))
            {
                targets[entry.Id] = customTarget;
            }
        }

        return targets;
    }

    private async Task<Dictionary<Guid, VaultCredential>> LoadUsableCredentialsAsync(
        IReadOnlyCollection<User_Tool> entries,
        IReadOnlyDictionary<Guid, ConnectorTarget> targetByEntryId)
    {
        var credentialTypeByCredentialId = new Dictionary<Guid, string?>();
        foreach (var entry in entries)
        {
            if (entry.CredentialId is not { } credentialId)
            {
                continue;
            }

            targetByEntryId.TryGetValue(entry.Id, out var target);
            credentialTypeByCredentialId[credentialId] = target?.CredentialType;
        }

        if (credentialTypeByCredentialId.Count == 0)
        {
            return [];
        }

        var credentialIds = credentialTypeByCredentialId.Keys.ToList();
        var credentials = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                credentialIds.Contains(w.Id) &&
                w.TenantId == _currentTenantService.CurrentTenantId &&
                !w.IsDisabled)
            .IgnoreQueryFilters()
            .ToListAsync();
        List<Guid> accessibleCredentialIds = credentials.Any(credential => credential.Scope == VaultCredentialScopeEnum.Space)
            ? await GetAccessibleCredentialIdsAsync()
            : [];
        return credentials
            .Where(credential => IsUsableCredential(
                credential,
                credentialTypeByCredentialId.GetValueOrDefault(credential.Id),
                accessibleCredentialIds))
            .ToDictionary(credential => credential.Id);
    }

    private async Task<ConnectorTarget?> LoadTargetAsync(User_Tool entry)
    {
        if (entry.PlatformToolId is { } platformToolId)
        {
            return await LoadUsablePlatformTargetAsync(platformToolId);
        }

        return entry.ToolId is { } toolId
            ? await LoadUsableCustomTargetAsync(toolId)
            : null;
    }

    private async Task<ConnectorTarget?> LoadUsablePlatformTargetAsync(Guid platformToolId)
    {
        var platformTool = await _unitOfWork.PlatformToolRepo
            .GetByConditionAsync(w => w.Id == platformToolId && !w.IsDisabled && w.IsActive)
            .FirstOrDefaultAsync();
        if (platformTool is null || !await _platformToolTenantService.IsEnabledAsync(platformToolId))
        {
            return null;
        }

        return PlatformTarget(platformTool);
    }

    private async Task<ConnectorTarget?> LoadUsableCustomTargetAsync(Guid toolId)
    {
        var customTool = await _unitOfWork.ToolRepo
            .GetByConditionAsync(BuildCustomToolsPredicate(await GetAccessibleCustomToolIdsAsync()))
            .IgnoreQueryFilters()
            .FirstOrDefaultAsync(w => w.Id == toolId);

        return customTool is null ? null : CustomTarget(customTool);
    }

    private ConnectorTarget PlatformTarget(PlatformTool platformTool)
    {
        var credentialType = ResolvePlatformCredentialType(platformTool.ParsedSchema);
        return new ConnectorTarget(
            platformTool.Id,
            ComponentTypeEnum.Platform,
            platformTool.Name,
            platformTool.Description,
            credentialType,
            null,
            ToolOperationHelpers.ExtractOperations(platformTool.ParsedSchema, true),
            false,
            null);
    }

    private static ConnectorTarget CustomTarget(Tool customTool) =>
        new(
            customTool.Id,
            ComponentTypeEnum.Custom,
            customTool.Name,
            customTool.Description,
            customTool.AuthenticationType == ToolAuthenticationTypeEnum.None
                ? null
                : nameof(VaultCredentialTypesEnum.CustomApiTool),
            customTool.IconUrl,
            ToolOperationHelpers.ExtractOperations(customTool.ParsedSchema, customTool.IsVerified),
            true,
            customTool.AuthenticationType);

    private ConnectorToolDto BuildConnector(
        ConnectorTarget target,
        User_Tool? entry,
        IReadOnlyDictionary<Guid, VaultCredential> credentials,
        Dictionary<string, string> iconLookup,
        IReadOnlySet<VaultCredentialTypesEnum> configuredTenantOAuthTypes)
    {
        var isAdded = entry?.IsActive == true;
        VaultCredential? credential = null;
        if (isAdded && entry?.CredentialId is { } credentialId)
        {
            credentials.TryGetValue(credentialId, out credential);
        }

        VaultCredentialTypesEnum? credentialType = null;
        if (!string.IsNullOrWhiteSpace(target.CredentialType) &&
            Enum.TryParse<VaultCredentialTypesEnum>(target.CredentialType, true, out var parsedCredentialType))
        {
            credentialType = parsedCredentialType;
        }

        var supportsOAuth = credentialType is { } oauthType &&
                            CorsairPluginResolver.ResolveOAuthPlugin(oauthType, _corsairConfigRepository) is not null;
        var supportsApiKey = target.AuthenticationType is not null and not ToolAuthenticationTypeEnum.None ||
                             (credentialType is { } apiKeyType && SupportsApiKey(apiKeyType));

        return new ConnectorToolDto
        {
            UserToolId = entry?.Id,
            ToolId = target.Id,
            Type = target.Type,
            Name = target.Name,
            Description = target.Description,
            Icon = ToolIconHelpers.ResolveIcon(target.Name, iconLookup),
            IconUrl = target.IconUrl,
            AuthenticationType = target.AuthenticationType,
            CredentialType = target.CredentialType,
            SupportsApiKey = supportsApiKey,
            SupportsOAuth = supportsOAuth,
            TenantOAuthAppConfigured = supportsOAuth &&
                                       credentialType is { } configuredType &&
                                       configuredTenantOAuthTypes.Contains(configuredType),
            IsAdded = isAdded,
            CredentialId = isAdded ? credential?.Id : null,
            CredentialName = isAdded ? credential?.Name : null,
            IsPersonalCredential = isAdded && credential?.Scope == VaultCredentialScopeEnum.User,
            Actions = entry?.Actions is null
                ? DefaultActions(target.Operations, target.IsCustom)
                : NormalizeActions(ReadActions(entry.Actions), target.Operations, target.IsCustom),
        };
    }

    private async Task<List<ConnectorTarget>> LoadUsablePlatformTargetsAsync(
        IReadOnlyCollection<Guid>? requestedIds = null)
    {
        var enabledToolIds = await _platformToolTenantService.GetEnabledToolIdsAsync();
        if (enabledToolIds.Count == 0)
        {
            return [];
        }

        var toolIds = enabledToolIds.ToList();
        if (requestedIds is not null)
        {
            var requested = requestedIds.ToHashSet();
            toolIds = toolIds.Where(requested.Contains).ToList();
            if (toolIds.Count == 0)
            {
                return [];
            }
        }

        var platformTools = await _unitOfWork.PlatformToolRepo
            .GetByConditionAsync(w => toolIds.Contains(w.Id) && !w.IsDisabled && w.IsActive)
            .OrderBy(o => o.Name)
            .ToListAsync();
        return platformTools.Select(PlatformTarget).ToList();
    }

    private async Task<List<ConnectorTarget>> LoadUsableCustomTargetsAsync(
        IReadOnlyCollection<Guid>? requestedIds = null)
    {
        var query = _unitOfWork.ToolRepo
            .GetByConditionAsync(BuildCustomToolsPredicate(await GetAccessibleCustomToolIdsAsync()))
            .IgnoreQueryFilters();
        if (requestedIds is not null)
        {
            var toolIds = requestedIds.ToList();
            if (toolIds.Count == 0)
            {
                return [];
            }

            query = query.Where(w => toolIds.Contains(w.Id));
        }

        var customTools = await query.OrderBy(o => o.Name).ToListAsync();
        return customTools.Select(CustomTarget).ToList();
    }

    private Expression<Func<Tool, bool>> BuildCustomToolsPredicate(Dictionary<Guid, ResourceAccessTypeEnum> accessibleToolIds)
    {
        var spaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;

        return ConnectorAccessHelpers.BuildUsableCustomToolsPredicate(
            _currentTenantService.CurrentTenantId,
            _currentTenantService.CurrentUserId,
            _currentTenantService.CurrentEnvType,
            spaceId,
            accessibleToolIds);
    }

    private Dictionary<Guid, ResourceAccessTypeEnum>? _accessibleCustomToolIds;

    private async Task<Dictionary<Guid, ResourceAccessTypeEnum>> GetAccessibleCustomToolIdsAsync()
    {
        if (_accessibleCustomToolIds is not null)
        {
            return _accessibleCustomToolIds;
        }

        var ids = await _resourceUserAccessService.GetAccessibleResourceIdsAsync(
            _currentTenantService.CurrentUserId,
            ResourceTypeEnum.Tool,
            ResourceAccessTypeEnum.Owner,
            ResourceAccessTypeEnum.View,
            ResourceAccessTypeEnum.Edit);

        _accessibleCustomToolIds = ids.ToDictionary(id => id, _ => ResourceAccessTypeEnum.View);
        return _accessibleCustomToolIds;
    }

    private async Task<List<Guid>> GetAccessibleCredentialIdsAsync() =>
        await _resourceUserAccessService.GetAccessibleResourceIdsAsync(
            _currentTenantService.CurrentUserId,
            ResourceTypeEnum.VaultCredential,
            ResourceAccessTypeEnum.Owner,
            ResourceAccessTypeEnum.View,
            ResourceAccessTypeEnum.Edit);

    private async Task<VaultCredential?> ResolveUsableCredentialAsync(
        Guid credentialId,
        string credentialType,
        IReadOnlyCollection<Guid> accessibleCredentialIds)
    {
        var credential = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                w.Id == credentialId &&
                w.TenantId == _currentTenantService.CurrentTenantId &&
                !w.IsDisabled)
            .IgnoreQueryFilters()
            .FirstOrDefaultAsync();

        return credential is not null &&
               IsUsableCredential(credential, credentialType, accessibleCredentialIds)
            ? credential
            : null;
    }

    private bool IsUsableCredential(
        VaultCredential credential,
        string? credentialType,
        IReadOnlyCollection<Guid> accessibleCredentialIds)
    {
        if (credential.IsDisabled ||
            credential.TenantId != _currentTenantService.CurrentTenantId ||
            string.IsNullOrWhiteSpace(credentialType) ||
            !string.Equals(credential.Type.ToString(), credentialType, StringComparison.OrdinalIgnoreCase))
        {
            return false;
        }

        var userId = _currentTenantService.CurrentUserId;
        if (credential.Scope == VaultCredentialScopeEnum.User)
        {
            return credential.CreatedByUserId == userId;
        }

        if (credential.Scope != VaultCredentialScopeEnum.Space ||
            credential.EnvType != _currentTenantService.CurrentEnvType)
        {
            return false;
        }

        var spaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;
        if (credential.SpaceId != spaceId)
        {
            return false;
        }

        return credential.IsTenantWideAccess ||
               credential.CreatedByUserId == userId ||
               accessibleCredentialIds.Contains(credential.Id);
    }

    private string? ResolvePlatformCredentialType(JsonDocument? parsedSchema)
    {
        var pluginId = ToolOperationHelpers.TryGetCorsairPluginId(parsedSchema);
        return string.IsNullOrWhiteSpace(pluginId)
            ? null
            : _corsairConfigRepository.GetVaultCredentialTypeForPluginId(pluginId);
    }

    private bool SupportsApiKey(VaultCredentialTypesEnum type) =>
        type == VaultCredentialTypesEnum.CustomApiTool ||
        CorsairPluginResolver.ResolveApiKeyPlugin(type, _corsairConfigRepository) is not null;

    private async Task<HashSet<VaultCredentialTypesEnum>> LoadConfiguredTenantOAuthTypesAsync()
    {
        var types = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                w.TenantId == _currentTenantService.CurrentTenantId &&
                w.Scope == VaultCredentialScopeEnum.Tenant &&
                !w.IsDisabled)
            .IgnoreQueryFilters()
            .Select(w => w.Type)
            .Distinct()
            .ToListAsync();
        return types.ToHashSet();
    }

    private Dictionary<string, string> BuildIconLookup()
    {
        var iconLookup = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        ToolIconHelpers.AddCamelIcons(iconLookup, _camelConnectorCatalogRepository.GetCatalog());
        ToolIconHelpers.AddCorsairIcons(iconLookup, _corsairIntegrationCatalogRepository.GetIconMap());
        return iconLookup;
    }

    private static bool IsReadOnlyMethod(string? method) =>
        string.Equals(method, "GET", StringComparison.OrdinalIgnoreCase) ||
        string.Equals(method, "HEAD", StringComparison.OrdinalIgnoreCase);

    private static List<ConnectorActionDto> DefaultActions(
        IEnumerable<UsableToolOperationDto> operations,
        bool isCustom) =>
        operations
            .Where(operation => !isCustom || operation.IsVerified)
            .Select(operation =>
            {
                var isReadOnly = !isCustom && IsReadOnlyMethod(operation.Method);
                return new ConnectorActionDto
                {
                    Action = operation.OperationId,
                    Approval = isReadOnly ? AutoApproval : HumanApproval,
                    Method = operation.Method,
                    Summary = operation.Summary,
                    IsReadOnly = isReadOnly,
                };
            })
            .ToList();

    private static List<ConnectorActionDto> NormalizeActions(
        IEnumerable<ConnectorActionDto> requested,
        IEnumerable<UsableToolOperationDto> operations,
        bool isCustom)
    {
        var operationMap = operations
            .Where(operation => !isCustom || operation.IsVerified)
            .GroupBy(operation => operation.OperationId, StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.First(), StringComparer.Ordinal);

        var actions = new List<ConnectorActionDto>();
        foreach (var requestedAction in requested)
        {
            if (!operationMap.TryGetValue(requestedAction.Action, out var operation))
            {
                continue;
            }

            // IMPORTANT NOTE: a custom tool declares its own HTTP methods, so a
            // "GET" is not proof of a read; IsReadOnly stays false for custom
            // and only controls the default, never the user's explicit choice.
            var isReadOnly = !isCustom && IsReadOnlyMethod(operation.Method);
            actions.Add(new ConnectorActionDto
            {
                Action = operation.OperationId,
                Approval = requestedAction.Approval == BlockedApproval ? BlockedApproval
                    : requestedAction.Approval == AutoApproval ? AutoApproval
                    : HumanApproval,
                Method = operation.Method,
                Summary = operation.Summary,
                IsReadOnly = isReadOnly,
            });
        }

        return actions;
    }

    private static List<ConnectorActionDto> ReadActions(JsonDocument? document)
    {
        if (document is null)
        {
            return [];
        }

        try
        {
            return document.RootElement.Deserialize<List<ConnectorActionDto>>(ActionJsonOptions) ?? [];
        }
        catch (System.Text.Json.JsonException)
        {
            return [];
        }
    }

    private static JsonDocument ToJsonDocument(List<ConnectorActionDto> actions) =>
        System.Text.Json.JsonSerializer.SerializeToDocument(actions, ActionJsonOptions);

    private sealed record ConnectorTarget(
        Guid Id,
        ComponentTypeEnum Type,
        string Name,
        string? Description,
        string? CredentialType,
        string? IconUrl,
        List<UsableToolOperationDto> Operations,
        bool IsCustom,
        ToolAuthenticationTypeEnum? AuthenticationType);
}
