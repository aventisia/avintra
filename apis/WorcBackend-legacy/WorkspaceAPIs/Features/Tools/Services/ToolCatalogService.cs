using WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;
using WorkspaceAPIs.Features.Corsair;
using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Services;

public class ToolCatalogService : IToolCatalogService
{
    private readonly IUnitOfWork _unitOfWork;
    private readonly ILogger<ToolCatalogService> _logger;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly CorsairConfigRepository _corsairConfigRepository;
    private readonly CorsairIntegrationCatalogRepository _corsairIntegrationCatalogRepository;
    private readonly IPlatformToolTenantService _platformToolTenantService;
    private readonly IResourceFlowAccessService _resourceFlowAccessService;

    public ToolCatalogService(
        IUnitOfWork unitOfWork,
        ILogger<ToolCatalogService> logger,
        IResourceUserAccessService resourceUserAccessService,
        ICurrentTenantService currentTenantService,
        CorsairConfigRepository corsairConfigRepository,
        CorsairIntegrationCatalogRepository corsairIntegrationCatalogRepository,
        IPlatformToolTenantService platformToolTenantService,
        IResourceFlowAccessService resourceFlowAccessService)
    {
        _unitOfWork = unitOfWork;
        _logger = logger;
        _resourceUserAccessService = resourceUserAccessService;
        _currentTenantService = currentTenantService;
        _corsairConfigRepository = corsairConfigRepository;
        _corsairIntegrationCatalogRepository = corsairIntegrationCatalogRepository;
        _platformToolTenantService = platformToolTenantService;
        _resourceFlowAccessService = resourceFlowAccessService;
    }

    public async Task<ServiceResponse<IEnumerable<UsableToolDto>>> GetUsableToolsAsync(Guid? flowId = null)
    {
        var serviceResponse = ServiceResponse<IEnumerable<UsableToolDto>>.Create(
            "Failed to fetch usable tools.",
            500);

        try
        {
            await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();

            var resourceAccessMap = await GetUsableToolsResourceAccessAsync();
            var assignedToolIds = await _resourceFlowAccessService.GetAssignedResourceIdsForFlowAsync(ResourceTypeEnum.Tool, flowId);

            var iconLookup = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            ToolIconHelpers.AddCorsairIcons(iconLookup, _corsairIntegrationCatalogRepository.GetIconMap());

            var customTools = await _unitOfWork.ToolRepo
                .GetByConditionAsync(BuildCustomToolsPredicate(resourceAccessMap, flowId.HasValue, assignedToolIds))
                .IgnoreQueryFilters()
                .Select(w => new UsableToolDto
                {
                    Id = w.Id,
                    Name = w.Name,
                    Description = w.Description,
                    IconUrl = w.IconUrl,
                    Type = w.Type,
                    AuthenticationType = w.AuthenticationType,
                    CredentialName = w.CredentialName,
                    IsActive = w.IsActive,
                    IsVerified = w.IsVerified,
                    IsDisabled = w.IsDisabled,
                })
                .ToListAsync();

            var platformTools = (await GetEnabledPlatformToolsAsync())
                .Select(w => new UsableToolDto
                {
                    Id = w.Id,
                    Name = w.Name,
                    Description = w.Description,
                    Type = ComponentTypeEnum.Platform,
                    IsActive = true,
                    IsVerified = true,
                    IsDisabled = false,
                });

            var usableTools = customTools.Concat(platformTools).ToList();
            if (!customTools.Any(tool => QueuesToolHelpers.IsQueuesToolName(tool.Name)))
            {
                usableTools.Add(CreateQueuesToolDto());
            }
            usableTools.AddRange(CreateM365AgentToolDtos()
                .Where(builtIn => !customTools.Any(tool => string.Equals(tool.Name, builtIn.Name, StringComparison.OrdinalIgnoreCase))));
            usableTools = usableTools.OrderBy(o => o.Name).ToList();

            foreach (var tool in usableTools)
            {
                tool.Icon = ToolIconHelpers.ResolveIcon(tool.Name, iconLookup);
            }

            return serviceResponse.Update(
                "Usable tools retrieved successfully.",
                200,
                usableTools);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch usable tools.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<UsableToolOperationsDto>> GetUsableToolOperationsAsync(Guid toolId)
    {
        var serviceResponse = ServiceResponse<UsableToolOperationsDto>.Create(
            "Failed to fetch usable tool operations.",
            500);

        try
        {
            await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();

            if (toolId == QueuesToolHelpers.ToolId)
            {
                return serviceResponse.Update(
                    "Usable tool operations retrieved successfully.",
                    200,
                    new UsableToolOperationsDto
                    {
                        CredentialType = null,
                        Operations = QueuesToolHelpers.GetOperations(),
                    });
            }

            if (toolId == M365AgentToolHelpers.OutlookToolId || toolId == M365AgentToolHelpers.SharePointToolId)
            {
                return serviceResponse.Update(
                    "Usable tool operations retrieved successfully.",
                    200,
                    new UsableToolOperationsDto
                    {
                        CredentialType = "M365",
                        Operations = M365AgentToolHelpers.GetOperations(toolId == M365AgentToolHelpers.OutlookToolId
                            ? M365AgentToolHelpers.OutlookToolName
                            : M365AgentToolHelpers.SharePointToolName),
                    });
            }

            var resourceAccessMap = await GetUsableToolsResourceAccessAsync();

            var tool = await _unitOfWork.ToolRepo
                .GetByConditionAsync(BuildCustomToolsPredicate(resourceAccessMap, false, new List<Guid>()))
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync(w => w.Id == toolId);

            if (tool is not null)
            {
                return serviceResponse.Update(
                    "Usable tool operations retrieved successfully.",
                    200,
                    new UsableToolOperationsDto
                    {
                        CredentialType = ResolveCredentialType(tool.Type, tool.ParsedSchema),
                        Operations = ToolOperationHelpers.ExtractOperations(tool.ParsedSchema, tool.IsVerified),
                    });
            }

            var platformTool = await _unitOfWork.PlatformToolRepo
                .GetByConditionAsync(w => w.Id == toolId && !w.IsDisabled && w.IsActive)
                .FirstOrDefaultAsync();

            if (platformTool is null || !await _platformToolTenantService.IsEnabledAsync(toolId))
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            return serviceResponse.Update(
                "Usable tool operations retrieved successfully.",
                200,
                new UsableToolOperationsDto
                {
                    CredentialType = ResolveCredentialType(ComponentTypeEnum.Platform, platformTool.ParsedSchema),
                    Operations = ToolOperationHelpers.ExtractOperations(platformTool.ParsedSchema, true),
                });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch operations for tool {ToolId}.", toolId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<IEnumerable<UsableToolCatalogItemDto>>> GetUsableToolCatalogAsync(Guid? flowId = null)
    {
        var serviceResponse = ServiceResponse<IEnumerable<UsableToolCatalogItemDto>>.Create(
            "Failed to fetch usable tool catalog.",
            500);

        try
        {
            await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();

            var resourceAccessMap = await GetUsableToolsResourceAccessAsync();
            var assignedToolIds = await _resourceFlowAccessService.GetAssignedResourceIdsForFlowAsync(ResourceTypeEnum.Tool, flowId);

            var iconLookup = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            ToolIconHelpers.AddCorsairIcons(iconLookup, _corsairIntegrationCatalogRepository.GetIconMap());

            var customTools = await _unitOfWork.ToolRepo
                .GetByConditionAsync(BuildCustomToolsPredicate(resourceAccessMap, flowId.HasValue, assignedToolIds))
                .OrderByDescending(o => o.CreatedOn)
                .IgnoreQueryFilters()
                .Select(w => new UsableToolCatalogItemDto
                {
                    Id = w.Id,
                    Name = w.Name,
                    Description = w.Description,
                    IconUrl = w.IconUrl,
                    Type = w.Type,
                    AuthenticationType = w.AuthenticationType,
                    CredentialName = w.CredentialName,
                    IsActive = w.IsActive,
                    IsVerified = w.IsVerified,
                    IsDisabled = w.IsDisabled,
                    Operations = w.ParsedSchema == null
                        ? new List<UsableToolOperationDto>()
                        : ToolOperationHelpers.ExtractOperations(w.ParsedSchema, w.IsVerified)
                })
                .ToListAsync();

            var platformTools = (await GetEnabledPlatformToolsAsync())
                .Select(w => new UsableToolCatalogItemDto
                {
                    Id = w.Id,
                    Name = w.Name,
                    Description = w.Description,
                    Type = ComponentTypeEnum.Platform,
                    IsActive = true,
                    IsVerified = true,
                    IsDisabled = false,
                    Operations = ToolOperationHelpers.ExtractOperations(w.ParsedSchema, true),
                });

            var usableTools = customTools.Concat(platformTools).ToList();
            if (!customTools.Any(tool => QueuesToolHelpers.IsQueuesToolName(tool.Name)))
            {
                usableTools.Add(CreateQueuesToolCatalogItemDto());
            }

            foreach (var tool in usableTools)
            {
                tool.Icon = ToolIconHelpers.ResolveIcon(tool.Name, iconLookup);
            }

            return serviceResponse.Update(
                "Usable tool catalog retrieved successfully.",
                200,
                usableTools);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch usable tool catalog.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<IEnumerable<ToolDto>>> GetPlatformToolsAsync()
    {
        var serviceResponse = ServiceResponse<IEnumerable<ToolDto>>.Create(
            "Failed to fetch platform tools.",
            500);

        try
        {
            await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();

            var enabledToolIds = await _platformToolTenantService.GetEnabledToolIdsAsync();

            var platformTools = await _unitOfWork.PlatformToolRepo
                .GetByConditionAsync(w => w.IsActive)
                .OrderBy(o => o.Name)
                .ToListAsync();

            var mappedTools = platformTools
                .Select(tool => ToolsHelpers.ToToolDto(
                    tool,
                    enabledToolIds.Contains(tool.Id),
                    includeSchema: false)
                )
                .OrderByDescending(o => o.IsPopular)
                .ToList();

            return serviceResponse.Update(
                "Platform tools retrieved successfully.",
                200,
                mappedTools);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch platform tools.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<IEnumerable<ToolDto>>> GetGlobalPlatformToolsAsync()
    {
        var serviceResponse = ServiceResponse<IEnumerable<ToolDto>>.Create(
            "Failed to fetch platform tools.",
            500);

        try
        {
            var enabledToolIds = await _platformToolTenantService.GetEnabledToolIdsAsync();

            var platformTools = await _unitOfWork.PlatformToolRepo
                .GetAllAsync()
                .OrderBy(o => o.Name)
                .ToListAsync();

            var mappedTools = platformTools
                .Select(tool => ToolsHelpers.ToToolDto(
                    tool,
                    enabledToolIds.Contains(tool.Id),
                    includeSchema: false))
                .OrderByDescending(o => o.IsPopular)
                .ToList();

            return serviceResponse.Update(
                "Platform tools retrieved successfully.",
                200,
                mappedTools);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch platform tools.");
        }

        return serviceResponse;
    }

    private UsableToolDto CreateQueuesToolDto() => new()
    {
        Id = QueuesToolHelpers.ToolId,
        Name = QueuesToolHelpers.ToolName,
        Description = "Work with queues: read queues and work items, and create, update, route or delete work items.",
        Type = ComponentTypeEnum.Platform,
        AuthenticationType = ToolAuthenticationTypeEnum.None,
        IsActive = true,
        IsVerified = true,
        IsDisabled = false,
    };

    private static UsableToolDto[] CreateM365AgentToolDtos() =>
    [
        CreateM365AgentToolDto(
            M365AgentToolHelpers.OutlookToolId,
            M365AgentToolHelpers.OutlookToolName,
            "Work with the mailboxes you choose: send, read and organise email with an application-access credential."),
        CreateM365AgentToolDto(
            M365AgentToolHelpers.SharePointToolId,
            M365AgentToolHelpers.SharePointToolName,
            "Work with the Documents library of the sites you choose with an application-access credential."),
    ];

    private static UsableToolDto CreateM365AgentToolDto(Guid id, string name, string description) => new()
    {
        Id = id,
        Name = name,
        Description = description,
        Type = ComponentTypeEnum.Platform,
        AuthenticationType = ToolAuthenticationTypeEnum.Bearer,
        IsActive = true,
        IsVerified = true,
        IsDisabled = false,
    };

    private UsableToolCatalogItemDto CreateQueuesToolCatalogItemDto() => new()
    {
        Id = QueuesToolHelpers.ToolId,
        Name = QueuesToolHelpers.ToolName,
        Description = "Work with queues: read queues and work items, and create, update, route or delete work items.",
        Type = ComponentTypeEnum.Platform,
        AuthenticationType = ToolAuthenticationTypeEnum.None,
        IsActive = true,
        IsVerified = true,
        IsDisabled = false,
        Operations = QueuesToolHelpers.GetOperations(),
    };

    private Task<Dictionary<Guid, ResourceAccessTypeEnum>> GetUsableToolsResourceAccessAsync() =>
        _resourceUserAccessService.GetAccessibleResourcesWithAccessAsync(
            _currentTenantService.CurrentUserId,
            ResourceTypeEnum.Tool,
            new[]
            {
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.View,
                ResourceAccessTypeEnum.Edit,
            });

    private async Task<List<PlatformTool>> GetEnabledPlatformToolsAsync()
    {
        var enabledToolIds = await _platformToolTenantService.GetEnabledToolIdsAsync();
        if (enabledToolIds.Count == 0)
        {
            return new List<PlatformTool>();
        }

        var toolIds = enabledToolIds.ToList();
        return await _unitOfWork.PlatformToolRepo
            .GetByConditionAsync(w => toolIds.Contains(w.Id) && !w.IsDisabled && w.IsActive)
            .OrderBy(o => o.Name)
            .ToListAsync();
    }

    private Expression<Func<Tool, bool>> BuildCustomToolsPredicate(
        Dictionary<Guid, ResourceAccessTypeEnum> resourceAccessMap,
        bool limitToAgent,
        List<Guid> assignedToolIds)
    {
        var currentUserId = _currentTenantService.CurrentUserId;
        var currentTenantId = _currentTenantService.CurrentTenantId;
        var currentEnvType = _currentTenantService.CurrentEnvType;

        Guid? targetSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
            ? null
            : _currentTenantService.CurrentSpaceId;

        return w =>
            w.IsActive &&
            !w.IsDisabled &&
            w.Type == ComponentTypeEnum.Custom &&
            w.TenantId == currentTenantId &&
            w.EnvType == currentEnvType &&
            w.SpaceId == targetSpaceId &&
            (w.IsTenantWideAccess ||
             (w.CreatedByUserId == currentUserId && !w.IsTenantWideAccess) ||
             resourceAccessMap.Keys.Contains(w.Id)) &&
            (!limitToAgent || !w.IsResourceAccessRestricted || assignedToolIds.Contains(w.Id));
    }

    private string? ResolveCredentialType(ComponentTypeEnum? type, JsonDocument? parsedSchema)
    {
        if (type == ComponentTypeEnum.Custom)
        {
            return VaultCredentialTypesEnum.CustomApiTool.ToString();
        }

        var pluginId = ToolOperationHelpers.TryGetCorsairPluginId(parsedSchema);
        return string.IsNullOrWhiteSpace(pluginId)
            ? null
            : _corsairConfigRepository.GetVaultCredentialTypeForPluginId(pluginId);
    }
}
