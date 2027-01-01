using WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;
using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Services;

public class ToolService : IToolService
{
    private readonly IUnitOfWork _unitOfWork;
    private readonly ILogger<ToolService> _logger;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly IResourceFlowAccessService _resourceFlowAccessService;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IUserManagementGuardService _userManagementGuardService;
    private readonly IPlatformToolTenantService _platformToolTenantService;
    private readonly Guid _currentUserId;

    public ToolService(
        IUnitOfWork unitOfWork,
        ILogger<ToolService> logger,
        IHttpContextAccessor httpContextAccessor,
        IResourceUserAccessService resourceUserAccessService,
        IResourceFlowAccessService resourceFlowAccessService,
        ICurrentTenantService currentTenantService,
        IUserManagementGuardService userManagementGuardService,
        IPlatformToolTenantService platformToolTenantService)
    {
        _unitOfWork = unitOfWork;
        _logger = logger;
        _resourceUserAccessService = resourceUserAccessService;
        _resourceFlowAccessService = resourceFlowAccessService;
        _currentTenantService = currentTenantService;
        _userManagementGuardService = userManagementGuardService;
        _platformToolTenantService = platformToolTenantService;
        _currentUserId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
    }

    public async Task<ServiceResponse<IEnumerable<ToolDto>>> GetToolsAsync(bool isPersonal)
    {
        var serviceResponse = ServiceResponse<IEnumerable<ToolDto>>.Create("Failed to fetch tools.", 500);

        try
        {
            List<Tool> toolList;
            Dictionary<Guid, ResourceAccessTypeEnum> resourceAccessMap = new();

            if (isPersonal)
            {
                toolList = await _unitOfWork.ToolRepo
                    .GetByConditionAsync(w => w.CreatedByUserId == _currentUserId && w.EnvType == _currentTenantService.CurrentEnvType)
                    .OrderByDescending(o => o.CreatedOn)
                    .Include(i => i.CreatedByUser)
                    .Include(i => i.LastModifiedByUser)
                    .ToListAsync();
            }
            else
            {
                resourceAccessMap = await _resourceUserAccessService.GetAccessibleResourcesWithAccessAsync(
                    _currentUserId,
                    ResourceTypeEnum.Tool,
                    new[]
                    {
                        ResourceAccessTypeEnum.Owner,
                        ResourceAccessTypeEnum.View,
                        ResourceAccessTypeEnum.Edit,
                    });

                toolList = await _unitOfWork.ToolRepo
                    .GetByConditionAsync(w =>
                        w.CreatedByUserId != _currentUserId &&
                        w.EnvType == _currentTenantService.CurrentEnvType &&
                        (w.IsTenantWideAccess || resourceAccessMap.Keys.Contains(w.Id)))
                    .OrderByDescending(o => o.CreatedOn)
                    .Include(i => i.CreatedByUser)
                    .Include(i => i.LastModifiedByUser)
                    .ToListAsync();
            }

            var mappedTools = toolList.Adapt<IEnumerable<ToolDto>>().ToList();
            mappedTools.ForEach(toolDto =>
            {
                toolDto.AccessLevel = isPersonal
                    ? ResourceAccessTypeEnum.Owner
                    : resourceAccessMap.GetValueOrDefault(toolDto.Id, ResourceAccessTypeEnum.View);
            });

            return serviceResponse.Update(
                "Tools retrieved successfully.",
                200,
                mappedTools);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch tools.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<TrueFalseResultDto>> IsToolNameAvailableAsync(CheckAvailabilityDto availabilityDto)
    {
        var serviceResponse = ServiceResponse<TrueFalseResultDto>.Create("Failed to check tool name availability.", 500);

        try
        {
            var normalizedName = availabilityDto.UserInput?.Trim();
            if (string.IsNullOrWhiteSpace(normalizedName))
            {
                return serviceResponse.Update(
                    "Tool name cannot be empty.",
                    200,
                    new TrueFalseResultDto { Result = false });
            }

            if (IsBuiltInToolName(normalizedName))
            {
                return serviceResponse.Update(
                    $"Tool name '{normalizedName}' is reserved.",
                    200,
                    new TrueFalseResultDto { Result = false });
            }

            var namePattern = ToolNameMatchHelpers.ToExactMatchPattern(normalizedName.ToLowerInvariant());

            var toolNameExists = await _unitOfWork.ToolRepo
                .GetByConditionAsync(w =>
                    (
                        w.Type == ComponentTypeEnum.Platform ||
                        (w.Type == ComponentTypeEnum.Custom &&
                        w.TenantId == _currentTenantService.CurrentTenantId)
                    ) &&
                    EF.Functions.ILike(w.Name, namePattern) &&
                    w.EnvType == _currentTenantService.CurrentEnvType
                )
                .IgnoreQueryFilters()
                .AnyAsync();

            if (toolNameExists)
            {
                return serviceResponse.Update(
                    $"Tool name '{normalizedName}' already exists.",
                    200,
                    new TrueFalseResultDto { Result = false });
            }

            var libraryNameExists = await _unitOfWork.PlatformToolRepo
                .GetByConditionAsync(w => EF.Functions.ILike(w.Name, namePattern))
                .AnyAsync();

            if (libraryNameExists)
            {
                return serviceResponse.Update(
                    $"Tool '{normalizedName}' already exists as a library tool.",
                    200,
                    new TrueFalseResultDto { Result = false });
            }

            return serviceResponse.Update(
                $"Tool name '{normalizedName}' is available.",
                200,
                new TrueFalseResultDto { Result = true });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to check tool name availability.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ToolDto>> GetToolByIdAsync(Guid toolId)
    {
        var serviceResponse = ServiceResponse<ToolDto>.Create("Failed to fetch tool.", 500);

        try
        {
            var tool = await _unitOfWork.ToolRepo
                .GetByConditionAsync(w => w.Id == toolId && w.EnvType == _currentTenantService.CurrentEnvType && (w.TenantId == _currentTenantService.CurrentTenantId || w.TenantId == Guid.Empty))
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .IgnoreQueryFilters()
                .SingleOrDefaultAsync();

            if (tool == null)
            {
                var platformTool = await _unitOfWork.PlatformToolRepo
                    .GetByConditionAsync(w => w.Id == toolId)
                    .FirstOrDefaultAsync();

                if (platformTool == null)
                {
                    return serviceResponse.Update("Tool not found.", 404);
                }

                await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();
                return serviceResponse.Update(
                    "Tool retrieved successfully.",
                    200,
                    ToolsHelpers.ToToolDto(
                        platformTool,
                        await _platformToolTenantService.IsEnabledAsync(platformTool.Id)));
            }

            var (canView, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _currentUserId,
                tool.Id,
                ResourceTypeEnum.Tool,
                tool.CreatedByUserId ?? Guid.Empty,
                tool.IsTenantWideAccess,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.View,
                    ResourceAccessTypeEnum.Edit,
                });

            if (!canView)
            {
                return serviceResponse.Update("You do not have permission to view this tool.", 403);
            }

            var toolDto = tool.Adapt<ToolDto>();

            // IMPORTANT NOTE: legacy ai_Tools rows can mirror a library catalog row, and library tools
            // are not editable through the tool endpoints, so the library identity and state win.
            var libraryToolDto = await FindLibraryToolDtoAsync(tool);
            if (libraryToolDto is not null)
            {
                return serviceResponse.Update(
                    "Tool retrieved successfully.",
                    200,
                    libraryToolDto);
            }

            return serviceResponse.Update(
                "Tool retrieved successfully.",
                200,
                toolDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch tool with ID {ToolId}.", toolId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ToolDto>> GetToolByNameAsync(string toolName)
    {
        var serviceResponse = ServiceResponse<ToolDto>.Create("Failed to fetch tool.", 500);

        try
        {
            if (string.IsNullOrWhiteSpace(toolName))
            {
                return serviceResponse.Update("Tool name is required.", 400);
            }

            var normalizedName = toolName.Trim().ToLowerInvariant();
            var namePattern = ToolNameMatchHelpers.ToExactMatchPattern(normalizedName);

            var toolCandidates = await _unitOfWork.ToolRepo
                .GetByConditionAsync(w =>
                    EF.Functions.ILike(w.Name, namePattern) &&
                    w.EnvType == _currentTenantService.CurrentEnvType &&
                    (w.TenantId == _currentTenantService.CurrentTenantId || w.TenantId == Guid.Empty))
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .IgnoreQueryFilters()
                .OrderBy(w => w.CreatedOn)
                .ToListAsync();

            // IMPORTANT NOTE: the unique index is TenantId + SpaceId + EnvType + Name, so resolution is
            // deterministic: the request's space first, then Central (null), then the oldest record.
            var requestSpaceId = _currentTenantService.CurrentSpaceId == Guid.Empty
                ? (Guid?)null
                : _currentTenantService.CurrentSpaceId;
            var tool = toolCandidates
                .OrderBy(w => w.SpaceId == requestSpaceId ? 0 : (w.SpaceId == null ? 1 : 2))
                .ThenBy(w => w.CreatedOn)
                .FirstOrDefault();

            if (tool == null)
            {
                var platformTool = await _unitOfWork.PlatformToolRepo
                    .GetByConditionAsync(w => EF.Functions.ILike(w.Name, namePattern))
                    .FirstOrDefaultAsync();

                if (platformTool == null)
                {
                    return serviceResponse.Update("Tool not found.", 404);
                }

                await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();
                return serviceResponse.Update(
                    "Tool retrieved successfully.",
                    200,
                    ToolsHelpers.ToToolDto(
                        platformTool,
                        await _platformToolTenantService.IsEnabledAsync(platformTool.Id)));
            }

            var (canView, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _currentUserId,
                tool.Id,
                ResourceTypeEnum.Tool,
                tool.CreatedByUserId ?? Guid.Empty,
                tool.IsTenantWideAccess,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.View,
                    ResourceAccessTypeEnum.Edit,
                });

            if (!canView)
            {
                return serviceResponse.Update("You do not have permission to view this tool.", 403);
            }

            var libraryToolDto = await FindLibraryToolDtoAsync(tool);
            if (libraryToolDto is not null)
            {
                return serviceResponse.Update(
                    "Tool retrieved successfully.",
                    200,
                    libraryToolDto);
            }

            return serviceResponse.Update(
                "Tool retrieved successfully.",
                200,
                tool.Adapt<ToolDto>());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to fetch tool with name {ToolName}.", toolName);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ToolDto>> InsertToolAsync(ToolDto toolDto)
    {
        var serviceResponse = ServiceResponse<ToolDto>.Create("Failed to create tool.", 500);

        try
        {
            var prodBlock = CreateResourceGuard.Validate<ToolDto>(
                _currentTenantService.CurrentEnvType,
                "tool");
            if (prodBlock != null)
            {
                return prodBlock;
            }

            toolDto = TrimDtoStringPropsUtil.TrimDtoStringProps(toolDto);

            if (string.IsNullOrWhiteSpace(toolDto.IconUrl))
            {
                toolDto.IconUrl = null;
            }

            if (string.IsNullOrWhiteSpace(toolDto.Name))
            {
                return serviceResponse.Update("Tool name cannot be empty.", 400);
            }

            if (IsBuiltInToolName(toolDto.Name))
            {
                return serviceResponse.Update($"Tool '{toolDto.Name}' is reserved.", 409);
            }

            var namePattern = ToolNameMatchHelpers.ToExactMatchPattern(toolDto.Name.ToLowerInvariant());

            var toolWithSameName = await _unitOfWork.ToolRepo
                .GetByConditionAsync(w =>
                    (
                        w.Type == ComponentTypeEnum.Platform ||
                        (w.Type == ComponentTypeEnum.Custom &&
                        w.TenantId == _currentTenantService.CurrentTenantId)
                    ) &&
                    EF.Functions.ILike(w.Name, namePattern) &&
                    w.EnvType == _currentTenantService.CurrentEnvType
                )
                .IgnoreQueryFilters()
                .AnyAsync();

            if (toolWithSameName)
            {
                return serviceResponse.Update($"Tool '{toolDto.Name}' already exists.", 409);
            }

            var libraryToolWithSameName = await _unitOfWork.PlatformToolRepo
                .GetByConditionAsync(w => EF.Functions.ILike(w.Name, namePattern))
                .AnyAsync();

            if (libraryToolWithSameName)
            {
                return serviceResponse.Update($"Tool '{toolDto.Name}' already exists as a library tool.", 409);
            }

            var toolToCreate = toolDto.Adapt<Tool>();
            toolToCreate.IsActive = true;
            toolToCreate.Type = ComponentTypeEnum.Custom;
            toolToCreate.EnvType = _currentTenantService.CurrentEnvType;
            toolToCreate.IsResourceAccessRestricted = true;
            toolToCreate.CreatedByUserId = _currentUserId;
            toolToCreate.LastModifiedByUserId = _currentUserId;
            toolToCreate.CreatedOn = DateTimeOffset.UtcNow;
            toolToCreate.LastModifiedOn = DateTimeOffset.UtcNow;
            toolToCreate.ParsedSchema = null;

            if (toolDto.ManualOperations is { Count: > 0 })
            {
                var (synthesizedSpec, parsedSchema, synthesisError) =
                    SynthesizeManualSchema(toolDto.ManualOperations, toolToCreate.Name);
                if (synthesisError is not null)
                {
                    return serviceResponse.Update(synthesisError, 400);
                }

                toolToCreate.OpenApiSpec = synthesizedSpec;
                toolToCreate.ParsedSchema = parsedSchema;
            }
            else if (!string.IsNullOrWhiteSpace(toolDto.OpenApiSpec))
            {
                var parsedSchema = OpenApiSpecHelpers.FlattenOpenApiSpec(toolDto.OpenApiSpec);
                if (parsedSchema is null)
                {
                    return serviceResponse.Update("The OpenAPI specification could not be parsed.", 400);
                }

                toolToCreate.ParsedSchema = parsedSchema;
            }

            var builtInAction = ToolOperationHelpers.FindBuiltInActionCollision(
                toolToCreate.Name,
                toolToCreate.ParsedSchema);
            if (builtInAction is not null)
            {
                return serviceResponse.Update(
                    $"Action '{builtInAction}' matches a built-in action name. Rename it before saving.",
                    400);
            }

            toolToCreate.IsVerified = ToolOperationHelpers.AreAllOperationsVerified(toolToCreate.ParsedSchema);

            if (!ToolOperationHelpers.HasUniqueOperationNames(toolToCreate.ParsedSchema))
            {
                return serviceResponse.Update("Method names must be unique, ignoring case.", 400);
            }

            try
            {
                await _unitOfWork.ExecuteInTransactionAsync(async () =>
                {
                    await _unitOfWork.ToolRepo.InsertAsync(toolToCreate);
                    if (!await _unitOfWork.SaveAsync())
                    {
                        throw new InvalidOperationException("The new tool was not persisted.");
                    }

                    if (!await _resourceUserAccessService.AssignOwnerAsync(_currentUserId, toolToCreate.Id, ResourceTypeEnum.Tool))
                    {
                        throw new InvalidOperationException("Tool ownership assignment failed.");
                    }
                });
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Failed to create tool '{ToolName}' with its ownership share.", toolDto.Name);
                return serviceResponse.Update("Failed to create the tool and assign its ownership.", 500);
            }

            return serviceResponse.Update(
                "Tool created successfully.",
                201,
                toolToCreate.Adapt<ToolDto>());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to create tool '{ToolName}'.", toolDto.Name);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ToolDto>> UpdateToolAsync(ToolDto toolDto)
    {
        var serviceResponse = ServiceResponse<ToolDto>.Create("Failed to update tool.", 500);

        try
        {
            toolDto = TrimDtoStringPropsUtil.TrimDtoStringProps(toolDto);

            if (string.IsNullOrWhiteSpace(toolDto.IconUrl))
            {
                toolDto.IconUrl = null;
            }

            var toolToUpdate = await _unitOfWork.ToolRepo
                .GetByConditionAsync(w => w.Id == toolDto.Id && w.EnvType == _currentTenantService.CurrentEnvType)
                .SingleOrDefaultAsync();

            if (toolToUpdate == null)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            if (await IsLibraryToolAsync(toolToUpdate))
            {
                return serviceResponse.Update("Library tools can only be updated from the tool library.", 403);
            }

            var prodUpdateBlock = ProdResourceUpdateGuard.Validate<ToolDto>(
                toolToUpdate.EnvType,
                _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()),
                "tool");
            if (prodUpdateBlock != null)
            {
                return prodUpdateBlock;
            }

            var (canEdit, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _currentUserId,
                toolToUpdate.Id,
                ResourceTypeEnum.Tool,
                toolToUpdate.CreatedByUserId ?? Guid.Empty,
                false,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.Edit,
                });

            if (!canEdit)
            {
                return serviceResponse.Update("You do not have access to update this tool.", 403);
            }

            if (string.IsNullOrWhiteSpace(toolDto.Name))
            {
                return serviceResponse.Update("Tool name cannot be empty.", 400);
            }

            if (IsBuiltInToolName(toolDto.Name))
            {
                return serviceResponse.Update($"Tool '{toolDto.Name}' is reserved.", 409);
            }

            var namePattern = ToolNameMatchHelpers.ToExactMatchPattern(toolDto.Name.ToLowerInvariant());

            var otherToolWithSameName = await _unitOfWork.ToolRepo
                .GetByConditionAsync(w =>
                    (
                        w.Type == ComponentTypeEnum.Platform ||
                        (w.Type == ComponentTypeEnum.Custom &&
                        w.TenantId == _currentTenantService.CurrentTenantId)
                    ) &&
                    EF.Functions.ILike(w.Name, namePattern) &&
                    w.EnvType == _currentTenantService.CurrentEnvType &&
                    w.Id != toolDto.Id)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (otherToolWithSameName != null)
            {
                return serviceResponse.Update($"Tool '{toolDto.Name}' already exists.", 409);
            }

            var libraryToolWithSameName = await _unitOfWork.PlatformToolRepo
                .GetByConditionAsync(w => EF.Functions.ILike(w.Name, namePattern))
                .AnyAsync();

            if (libraryToolWithSameName)
            {
                return serviceResponse.Update($"Tool '{toolDto.Name}' already exists as a library tool.", 409);
            }

            var nextOpenApiSpec = toolToUpdate.OpenApiSpec;
            var nextParsedSchema = toolToUpdate.ParsedSchema;

            var isManualTool = string.IsNullOrWhiteSpace(toolToUpdate.OpenApiSpec) ||
                               ManualOpenApiSynthesizer.IsSynthesizedSpec(toolToUpdate.OpenApiSpec);

            if (isManualTool && toolDto.ManualOperations is { Count: > 0 })
            {
                var (synthesizedSpec, parsedSchema, synthesisError) =
                    SynthesizeManualSchema(toolDto.ManualOperations, toolToUpdate.Name);
                if (synthesisError is not null)
                {
                    return serviceResponse.Update(synthesisError, 400);
                }

                nextOpenApiSpec = synthesizedSpec;
                nextParsedSchema =
                    ToolOperationHelpers.CopyOperationVerification(
                        toolToUpdate.ParsedSchema,
                        parsedSchema,
                        toolToUpdate.IsVerified);
            }
            else if (!isManualTool &&
                     !string.IsNullOrWhiteSpace(toolDto.OpenApiSpec) &&
                     toolToUpdate.OpenApiSpec != toolDto.OpenApiSpec)
            {
                var parsedSchema = OpenApiSpecHelpers.FlattenOpenApiSpec(toolDto.OpenApiSpec);
                if (parsedSchema is null)
                {
                    return serviceResponse.Update("The OpenAPI specification could not be parsed.", 400);
                }

                nextOpenApiSpec = toolDto.OpenApiSpec;
                nextParsedSchema =
                    ToolOperationHelpers.CopyOperationVerification(
                        toolToUpdate.ParsedSchema,
                        parsedSchema,
                        toolToUpdate.IsVerified);
            }

            var builtInAction = ToolOperationHelpers.FindBuiltInActionCollision(
                toolToUpdate.Name,
                nextParsedSchema);
            if (builtInAction is not null)
            {
                return serviceResponse.Update(
                    $"Action '{builtInAction}' matches a built-in action name. Rename it before saving.",
                    400);
            }

            var nextIsVerified = ToolOperationHelpers.AreAllOperationsVerified(
                nextParsedSchema,
                toolToUpdate.IsVerified);

            if (!ToolOperationHelpers.HasUniqueOperationNames(nextParsedSchema))
            {
                return serviceResponse.Update("Method names must be unique, ignoring case.", 400);
            }

            toolToUpdate.Description = toolDto.Description;
            toolToUpdate.IconUrl = toolDto.IconUrl;
            toolToUpdate.BaseUrl = toolDto.BaseUrl;
            toolToUpdate.AuthenticationType = toolDto.AuthenticationType;
            toolToUpdate.CredentialName = toolDto.CredentialName;
            toolToUpdate.FollowRedirects = toolDto.FollowRedirects;
            toolToUpdate.IsTenantWideAccess = toolDto.IsTenantWideAccess;
            toolToUpdate.OpenApiSpec = nextOpenApiSpec;
            toolToUpdate.ParsedSchema = nextParsedSchema;
            toolToUpdate.IsVerified = nextIsVerified;
            toolToUpdate.LastModifiedByUserId = _currentUserId;
            toolToUpdate.LastModifiedOn = DateTimeOffset.UtcNow;

            if (toolDto.IsDisabled.HasValue)
            {
                toolToUpdate.IsDisabled = toolDto.IsDisabled.Value;
            }

            _unitOfWork.ToolRepo.Update(toolToUpdate);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to save updated tool {ToolId}.", toolDto.Id);
                return serviceResponse;
            }

            return serviceResponse.Update(
                "Tool updated successfully.",
                200,
                toolToUpdate.Adapt<ToolDto>());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to update tool {ToolId}.", toolDto.Id);
        }

        return serviceResponse;
    }

    private async Task<bool> IsLibraryToolAsync(Tool tool)
    {
        if (tool.Type == ComponentTypeEnum.Platform)
        {
            return true;
        }

        return await FindLibraryToolAsync(tool.Id, tool.Name) is not null;
    }

    private async Task<ToolDto?> FindLibraryToolDtoAsync(Tool tool)
    {
        if (tool.Type != ComponentTypeEnum.Platform)
        {
            return null;
        }

        var libraryTool = await FindLibraryToolAsync(tool.Id, tool.Name);
        if (libraryTool is null)
        {
            return null;
        }

        await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();
        return ToolsHelpers.ToToolDto(
            libraryTool,
            await _platformToolTenantService.IsEnabledAsync(libraryTool.Id));
    }

    private async Task<PlatformTool?> FindLibraryToolAsync(Guid toolId, string toolName)
    {
        var libraryTool = await _unitOfWork.PlatformToolRepo
            .GetByConditionAsync(w => w.Id == toolId)
            .FirstOrDefaultAsync();

        if (libraryTool is not null || string.IsNullOrWhiteSpace(toolName))
        {
            return libraryTool;
        }

        var namePattern = ToolNameMatchHelpers.ToExactMatchPattern(toolName.Trim().ToLowerInvariant());
        return await _unitOfWork.PlatformToolRepo
            .GetByConditionAsync(w => EF.Functions.ILike(w.Name, namePattern))
            .FirstOrDefaultAsync();
    }

    private static bool IsBuiltInToolName(string? name)
        => QueuesToolHelpers.IsQueuesToolName(name) || M365AgentToolHelpers.IsAgentToolName(name);

    private static (string? Spec, JsonDocument? ParsedSchema, string? Error) SynthesizeManualSchema(
        List<ManualToolOperationDto> manualOperations,
        string toolName)
    {
        var (synthesizedSpec, synthesisError) = ManualOpenApiSynthesizer.Synthesize(manualOperations, toolName);
        if (synthesisError is not null)
        {
            return (null, null, synthesisError);
        }

        if (synthesizedSpec is null)
        {
            return (null, null, "At least one valid operation (method and endpoint) is required.");
        }

        var parsedSchema = OpenApiSpecHelpers.FlattenOpenApiSpec(synthesizedSpec);
        return parsedSchema is null
            ? (null, null, "The synthesized OpenAPI specification could not be parsed.")
            : (synthesizedSpec, parsedSchema, null);
    }

    public async Task<ServiceResponse<bool>> DeleteToolAsync(Guid toolId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete tool.", 500, false);

        try
        {
            var toolToDelete = await _unitOfWork.ToolRepo
                .GetByConditionAsync(w => w.Id == toolId && w.EnvType == _currentTenantService.CurrentEnvType)
                .SingleOrDefaultAsync();

            if (toolToDelete == null)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            if (await IsLibraryToolAsync(toolToDelete))
            {
                return serviceResponse.Update("Library tools can only be deleted from the tool library.", 403);
            }

            var namePattern = ToolNameMatchHelpers.ToExactMatchPattern(toolToDelete.Name.ToLowerInvariant());
            var guardBlock = await DeleteResourceGuard.ValidateAsync(
                _unitOfWork.ToolRepo,
                toolToDelete.EnvType,
                toolToDelete.Name,
                w => EF.Functions.ILike(w.Name, namePattern) &&
                     w.EnvType == ConfigureEnvironmentType.Prod &&
                     w.TenantId == toolToDelete.TenantId &&
                     w.SpaceId == toolToDelete.SpaceId,
                "tool");
            if (guardBlock != null)
            {
                return guardBlock;
            }

            var (canDelete, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _currentUserId,
                toolToDelete.Id,
                ResourceTypeEnum.Tool,
                toolToDelete.CreatedByUserId ?? Guid.Empty,
                false,
                new[] { ResourceAccessTypeEnum.Owner });

            if (!canDelete)
            {
                return serviceResponse.Update("You do not have access to delete this tool.", 403);
            }

            await _resourceUserAccessService.DeleteResourceUserAccessesAsync(toolToDelete.Id, ResourceTypeEnum.Tool);
            await _resourceFlowAccessService.DeleteResourceFlowAccessesAsync(ResourceTypeEnum.Tool, toolToDelete.Id);
            _unitOfWork.ToolRepo.Delete(toolToDelete);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to delete tool {ToolId}.", toolId);
                return serviceResponse;
            }

            return serviceResponse.Update("Tool deleted successfully.", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to delete tool {ToolId}.", toolId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<int>> DeleteMultipleToolsAsync(IEnumerable<Guid> toolIds)
    {
        var serviceResponse = ServiceResponse<int>.Create("Failed to delete tools.", 500, 0);

        try
        {
            var toolsToDelete = await _unitOfWork.ToolRepo
                .GetByConditionAsync(w => toolIds.Contains(w.Id) && w.EnvType == _currentTenantService.CurrentEnvType)
                .ToListAsync();

            if (toolsToDelete.Count == 0)
            {
                return serviceResponse.Update("No tools found to delete.", 404);
            }

            var blockedNames = new List<string>();
            foreach (var tool in toolsToDelete)
            {
                if (await IsLibraryToolAsync(tool))
                {
                    return serviceResponse.Update("Library tools can only be deleted from the tool library.", 403, 0);
                }

                var (canDelete, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                    _currentUserId,
                    tool.Id,
                    ResourceTypeEnum.Tool,
                    tool.CreatedByUserId ?? Guid.Empty,
                    false,
                    new[] { ResourceAccessTypeEnum.Owner });

                if (!canDelete)
                {
                    return serviceResponse.Update("You do not have access to delete one or more selected tools.", 403);
                }

                var namePattern = ToolNameMatchHelpers.ToExactMatchPattern(tool.Name.ToLowerInvariant());
                var guardBlock = await DeleteResourceGuard.ValidateAsync(
                    _unitOfWork.ToolRepo,
                    tool.EnvType,
                    tool.Name,
                    w => EF.Functions.ILike(w.Name, namePattern) &&
                         w.EnvType == ConfigureEnvironmentType.Prod &&
                         w.TenantId == tool.TenantId &&
                         w.SpaceId == tool.SpaceId,
                    "tool");
                if (guardBlock != null)
                {
                    blockedNames.Add(tool.Name);
                }
            }

            if (blockedNames.Count > 0)
            {
                return serviceResponse.Update(
                    $"Cannot delete the following tool(s) because they are published (PROD) or have a same-name PROD version: {string.Join(", ", blockedNames)}",
                    400,
                    0);
            }

            var deletedToolIds = toolsToDelete.Select(tool => tool.Id).ToList();
            await _resourceUserAccessService.DeleteResourceUserAccessesAsync(deletedToolIds, ResourceTypeEnum.Tool);
            await _resourceFlowAccessService.DeleteResourceFlowAccessesAsync(ResourceTypeEnum.Tool, deletedToolIds);
            _unitOfWork.ToolRepo.Delete(toolsToDelete);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to delete {Count} tools.", toolsToDelete.Count);
                return serviceResponse;
            }

            return serviceResponse.Update(
                $"{toolsToDelete.Count} tool(s) deleted successfully.",
                200,
                toolsToDelete.Count);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to delete multiple tools.");
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ToolDto>> SetToolActiveStateAsync(Guid toolId, bool isActive)
    {
        var serviceResponse = ServiceResponse<ToolDto>.Create(
            $"Failed to {(isActive ? "activate" : "deactivate")} tool.",
            500);

        try
        {
            var toolToUpdate = await _unitOfWork.ToolRepo
                .GetByConditionAsync(w => w.Id == toolId && w.EnvType == _currentTenantService.CurrentEnvType)
                .SingleOrDefaultAsync();

            if (toolToUpdate == null)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            if (await IsLibraryToolAsync(toolToUpdate))
            {
                return serviceResponse.Update("Library tools can only be switched on or off from the tool library.", 403);
            }

            var prodUpdateBlock = ProdResourceUpdateGuard.Validate<ToolDto>(
                toolToUpdate.EnvType,
                _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()),
                "tool");
            if (prodUpdateBlock != null)
            {
                return prodUpdateBlock;
            }

            var (canEdit, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _currentUserId,
                toolToUpdate.Id,
                ResourceTypeEnum.Tool,
                toolToUpdate.CreatedByUserId ?? Guid.Empty,
                false,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.Edit,
                });

            if (!canEdit)
            {
                return serviceResponse.Update($"You do not have access to {(isActive ? "activate" : "deactivate")} this tool.", 403);
            }

            toolToUpdate.IsActive = isActive;
            toolToUpdate.LastModifiedByUserId = _currentUserId;
            toolToUpdate.LastModifiedOn = DateTimeOffset.UtcNow;
            _unitOfWork.ToolRepo.Update(toolToUpdate);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to set active state for tool {ToolId}.", toolId);
                return serviceResponse;
            }

            return serviceResponse.Update(
                $"Tool {(isActive ? "activated" : "deactivated")} successfully.",
                200,
                toolToUpdate.Adapt<ToolDto>());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to set active state for tool {ToolId}.", toolId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ToolDto>> SetToolEnabledStateAsync(Guid toolId, bool isEnabled)
    {
        var serviceResponse = ServiceResponse<ToolDto>.Create(
            $"Failed to {(isEnabled ? "enable" : "disable")} library tool.",
            500);

        try
        {
            var platformTool = await _unitOfWork.PlatformToolRepo
                .GetByConditionAsync(w => w.Id == toolId)
                .FirstOrDefaultAsync();

            var tenantId = _currentTenantService.CurrentTenantId;
            if (platformTool == null || tenantId == Guid.Empty)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            if (platformTool.IsDisabled || !platformTool.IsActive)
            {
                return serviceResponse.Update("Library tool is disabled.", 400);
            }

            // IMPORTANT NOTE: popular tools are switched on lazily, so a disable that arrives first
            // must materialize the tenant or the mapping it deletes does not exist yet.
            await _platformToolTenantService.EnsureCurrentTenantMaterializedAsync();

            var existingMapping = await _unitOfWork.TenantPlatformToolRepo
                .GetByConditionAsync(w => w.TenantId == tenantId && w.PlatformToolId == toolId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (isEnabled && existingMapping == null)
            {
                await _unitOfWork.TenantPlatformToolRepo.InsertAsync(new TenantPlatformTool
                {
                    Id = Guid.NewGuid(),
                    TenantId = tenantId,
                    PlatformToolId = toolId,
                    CreatedByUserId = _currentUserId,
                    CreatedOn = DateTimeOffset.UtcNow,
                });

                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Failed to enable library tool {ToolId} for tenant {TenantId}.", toolId, tenantId);
                    return serviceResponse;
                }
            }
            else if (!isEnabled && existingMapping != null)
            {
                _unitOfWork.TenantPlatformToolRepo.Delete(existingMapping);

                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Failed to disable library tool {ToolId} for tenant {TenantId}.", toolId, tenantId);
                    return serviceResponse;
                }
            }

            return serviceResponse.Update(
                $"Library tool {(isEnabled ? "enabled" : "disabled")} successfully.",
                200,
                ToolsHelpers.ToToolDto(platformTool, isEnabled));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to set enabled state for library tool {ToolId}.", toolId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<ToolDto>> SetToolGlobalStateAsync(Guid toolId, bool isEnabled)
    {
        var serviceResponse = ServiceResponse<ToolDto>.Create(
            $"Failed to {(isEnabled ? "enable" : "disable")} global library tool.",
            500);

        try
        {
            var platformTool = await _unitOfWork.PlatformToolRepo
                .GetByConditionAsync(w => w.Id == toolId)
                .FirstOrDefaultAsync();

            if (platformTool == null)
            {
                return serviceResponse.Update("Tool not found.", 404);
            }

            if (platformTool.IsDisabled)
            {
                return serviceResponse.Update("Library tool is disabled.", 400);
            }

            platformTool.IsActive = isEnabled;
            _unitOfWork.PlatformToolRepo.Update(platformTool);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to set global state for library tool {ToolId}.", toolId);
                return serviceResponse;
            }

            var enabled = await _platformToolTenantService.IsEnabledAsync(toolId);
            return serviceResponse.Update(
                $"Library tool {(isEnabled ? "enabled" : "disabled")} globally.",
                200,
                ToolsHelpers.ToToolDto(platformTool, enabled));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to set global state for library tool {ToolId}.", toolId);
        }

        return serviceResponse;
    }

}
