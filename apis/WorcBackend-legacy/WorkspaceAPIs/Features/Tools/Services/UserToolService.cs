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
            var credentials = await LoadCredentialsAsync(entries);

            var connectors = new List<ConnectorToolDto>();
            if (addedOnly)
            {
                foreach (var entry in entries.Where(w => w.IsActive))
                {
                    var target = await LoadTargetAsync(entry);
                    if (target is not null)
                    {
                        connectors.Add(BuildConnector(target, entry, credentials, iconLookup));
                    }
                }
            }
            else
            {
                var platformTools = await GetUsablePlatformToolsAsync();
                var customTools = await GetUsableCustomToolsAsync();

                foreach (var platformTool in platformTools)
                {
                    var target = PlatformTarget(platformTool);
                    var entry = entries.FirstOrDefault(w => w.PlatformToolId == platformTool.Id);
                    connectors.Add(BuildConnector(target, entry, credentials, iconLookup));
                }

                foreach (var customTool in customTools)
                {
                    var target = CustomTarget(customTool);
                    var entry = entries.FirstOrDefault(w => w.ToolId == customTool.Id);
                    connectors.Add(BuildConnector(target, entry, credentials, iconLookup));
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

            var credentials = await LoadCredentialsAsync([entry]);
            return serviceResponse.Update(
                "Connector added.",
                200,
                BuildConnector(target, entry, credentials, BuildIconLookup()));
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

            var credentials = await LoadCredentialsAsync([entry]);
            return serviceResponse.Update(
                "Connector actions updated.",
                200,
                BuildConnector(target, entry, credentials, BuildIconLookup()));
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
                BuildConnector(target, entry, new Dictionary<Guid, VaultCredential> { [credential.Id] = credential }, BuildIconLookup()));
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
        var requestedIds = (connectorIds ?? [])
            .Concat(mentionedConnectorIds ?? [])
            .Where(id => id != Guid.Empty)
            .Distinct()
            .Take(MaxLandingConnectorIds)
            .ToList();
        if (requestedIds.Count == 0)
        {
            return [];
        }

        var mentionedIds = (mentionedConnectorIds ?? [])
            .Where(id => id != Guid.Empty)
            .ToHashSet();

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

        var accessibleCredentialIds = await GetAccessibleCredentialIdsAsync();
        var resolved = new List<ResolvedConnectorTool>();
        foreach (var entry in entries)
        {
            var target = await LoadTargetAsync(entry);
            if (target is null || string.IsNullOrWhiteSpace(target.CredentialType) || entry.CredentialId is null)
            {
                continue;
            }

            var credential = await ResolveUsableCredentialAsync(
                entry.CredentialId.Value,
                target.CredentialType,
                accessibleCredentialIds);
            if (credential is null)
            {
                continue;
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
                CredentialId = credential.Id,
                CredentialName = credential.Name,
                IsPersonalCredential = credential.Scope == VaultCredentialScopeEnum.User,
                IsMentioned = mentionedIds.Contains(entry.Id),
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

    private async Task<Dictionary<Guid, VaultCredential>> LoadCredentialsAsync(IReadOnlyCollection<User_Tool> entries)
    {
        var credentialIds = entries
            .Where(w => w.CredentialId is not null)
            .Select(w => w.CredentialId!.Value)
            .Distinct()
            .ToList();
        if (credentialIds.Count == 0)
        {
            return [];
        }

        var credentials = await _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                credentialIds.Contains(w.Id) &&
                w.TenantId == _currentTenantService.CurrentTenantId)
            .IgnoreQueryFilters()
            .ToListAsync();

        return credentials.ToDictionary(w => w.Id);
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
            nameof(VaultCredentialTypesEnum.CustomApiTool),
            customTool.IconUrl,
            ToolOperationHelpers.ExtractOperations(customTool.ParsedSchema, customTool.IsVerified),
            true,
            customTool.AuthenticationType);

    private ConnectorToolDto BuildConnector(
        ConnectorTarget target,
        User_Tool? entry,
        IReadOnlyDictionary<Guid, VaultCredential> credentials,
        Dictionary<string, string> iconLookup)
    {
        var isAdded = entry?.IsActive == true;
        VaultCredential? credential = null;
        if (isAdded && entry?.CredentialId is { } credentialId)
        {
            credentials.TryGetValue(credentialId, out credential);
        }

        var supportsOAuth = target.CredentialType is not null && SupportsOAuth(target.CredentialType);
        var supportsApiKey = target.AuthenticationType is not null and not ToolAuthenticationTypeEnum.None ||
                            target.IsCustom ||
                            (target.CredentialType is not null && SupportsApiKey(target.CredentialType));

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
            TenantOAuthAppConfigured = supportsOAuth && IsTenantOAuthAppConfigured(target.CredentialType!),
            IsAdded = isAdded,
            CredentialId = isAdded ? entry?.CredentialId : null,
            CredentialName = isAdded ? credential?.Name : null,
            IsPersonalCredential = isAdded && credential?.Scope == VaultCredentialScopeEnum.User,
            Actions = entry?.Actions is null
                ? DefaultActions(target.Operations, target.IsCustom)
                : NormalizeActions(ReadActions(entry.Actions), target.Operations, target.IsCustom),
        };
    }

    private async Task<List<PlatformTool>> GetUsablePlatformToolsAsync()
    {
        var enabledToolIds = await _platformToolTenantService.GetEnabledToolIdsAsync();
        if (enabledToolIds.Count == 0)
        {
            return [];
        }

        var toolIds = enabledToolIds.ToList();
        return await _unitOfWork.PlatformToolRepo
            .GetByConditionAsync(w => toolIds.Contains(w.Id) && !w.IsDisabled && w.IsActive)
            .OrderBy(o => o.Name)
            .ToListAsync();
    }

    private async Task<List<Tool>> GetUsableCustomToolsAsync() =>
        await _unitOfWork.ToolRepo
            .GetByConditionAsync(BuildCustomToolsPredicate(await GetAccessibleCustomToolIdsAsync()))
            .IgnoreQueryFilters()
            .OrderBy(o => o.Name)
            .ToListAsync();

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
        if (credential is null ||
            !string.Equals(credential.Type.ToString(), credentialType, StringComparison.OrdinalIgnoreCase))
        {
            return null;
        }

        var userId = _currentTenantService.CurrentUserId;
        if (credential.Scope == VaultCredentialScopeEnum.User)
        {
            return credential.CreatedByUserId == userId ? credential : null;
        }

        if (credential.Scope != VaultCredentialScopeEnum.Space ||
            credential.EnvType != _currentTenantService.CurrentEnvType)
        {
            return null;
        }

        var spaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? (Guid?)null
            : _currentTenantService.CurrentSpaceId;
        if (credential.SpaceId != spaceId)
        {
            return null;
        }

        return credential.IsTenantWideAccess ||
               credential.CreatedByUserId == userId ||
               accessibleCredentialIds.Contains(credential.Id)
            ? credential
            : null;
    }

    private string? ResolvePlatformCredentialType(JsonDocument? parsedSchema)
    {
        var pluginId = ToolOperationHelpers.TryGetCorsairPluginId(parsedSchema);
        return string.IsNullOrWhiteSpace(pluginId)
            ? null
            : _corsairConfigRepository.GetVaultCredentialTypeForPluginId(pluginId);
    }

    private bool SupportsOAuth(string credentialType) =>
        Enum.TryParse<VaultCredentialTypesEnum>(credentialType, true, out var type) &&
        CorsairPluginResolver.ResolveOAuthPlugin(type, _corsairConfigRepository) is not null;

    private bool SupportsApiKey(string credentialType) =>
        Enum.TryParse<VaultCredentialTypesEnum>(credentialType, true, out var type) &&
        (type == VaultCredentialTypesEnum.CustomApiTool ||
         CorsairPluginResolver.ResolveApiKeyPlugin(type, _corsairConfigRepository) is not null);

    private bool IsTenantOAuthAppConfigured(string credentialType) =>
        Enum.TryParse<VaultCredentialTypesEnum>(credentialType, true, out var type) &&
        _unitOfWork.VaultCredentialRepo
            .GetByConditionAsync(w =>
                w.TenantId == _currentTenantService.CurrentTenantId &&
                w.Scope == VaultCredentialScopeEnum.Tenant &&
                w.Type == type &&
                !w.IsDisabled)
            .IgnoreQueryFilters()
            .Any();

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
            .Select(operation => new ConnectorActionDto
            {
                Action = operation.OperationId,
                Approval = AutoApproval,
                Method = operation.Method,
                Summary = operation.Summary,
                IsReadOnly = !isCustom && IsReadOnlyMethod(operation.Method),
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
            // "GET" is not proof of a read; IsReadOnly stays false for custom.
            // The approval the user picked is honored as-is, including Auto
            // for writes, so the detail-page dropdown sticks.
            var isReadOnly = !isCustom && IsReadOnlyMethod(operation.Method);
            actions.Add(new ConnectorActionDto
            {
                Action = operation.OperationId,
                Approval = requestedAction.Approval == AutoApproval ? AutoApproval
                    : requestedAction.Approval == BlockedApproval ? BlockedApproval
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
