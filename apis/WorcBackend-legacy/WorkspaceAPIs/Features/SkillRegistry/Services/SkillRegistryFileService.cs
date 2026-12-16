namespace WorkspaceAPIs.Services;

/// <summary>
/// Handles CRUD operations for skill registry files.
/// </summary>
public class SkillRegistryFileService : ISkillRegistryFileService
{
    private readonly ILogger<SkillRegistryFileService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly Guid _userId;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly IUserManagementGuardService _userManagementGuardService;
    private readonly SkillScriptConfig _skillScriptConfig;

    public SkillRegistryFileService(
        ILogger<SkillRegistryFileService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService,
        IResourceUserAccessService resourceUserAccessService,
        IUserManagementGuardService userManagementGuardService,
        SkillScriptConfig skillScriptConfig)
    {
        // Extract current user ID from JWT claim; fallback to empty Guid when missing.
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        _logger = logger;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _resourceUserAccessService = resourceUserAccessService;
        _userManagementGuardService = userManagementGuardService;
        _skillScriptConfig = skillScriptConfig;
    }

    private bool LacksLibraryWriteRole(Skill skill)
    {
        if (skill.Type != ComponentTypeEnum.Platform)
        {
            return false;
        }

        var isSuperAdmin = _userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString());
        return skill.IsGlobal
            ? !isSuperAdmin
            : !(isSuperAdmin ||
                _userManagementGuardService.HasRole(CustomRolesEnum.TA.ToString()) ||
                _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()));
    }

    private bool LacksSkillScriptRole() =>
        !(_userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString()) ||
          _userManagementGuardService.HasRole(CustomRolesEnum.TA.ToString()) ||
          _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()));


    private bool IsCustomSkillOutsideCallerScope(Skill skill)
    {
        if (skill.Type == ComponentTypeEnum.Platform)
        {
            return false;
        }

        var currentSpaceId = _currentTenantService.CurrentSpaceId;
        return skill.TenantId != _currentTenantService.CurrentTenantId ||
               (currentSpaceId == Guid.Empty ? skill.SpaceId != null : skill.SpaceId != currentSpaceId);
    }

    /// <summary>
    /// Retrieves all files registered under a specific skill.
    /// </summary>
    public async Task<ServiceResponse<IEnumerable<SkillFileDto>>> GetSkillFilesAsync(Guid skillId)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<IEnumerable<SkillFileDto>>.Create("Failed to retrieve skill files. Please try again", 400);

        try
        {
            // Validate the provided skill ID.
            if (skillId == Guid.Empty)
            {
                serviceResponse.Message = "A valid skill ID is required to retrieve files";
                return serviceResponse;
            }

            // Retrieve the skill and verify access.
            // IMPORTANT NOTE: platform rows are tenant-scoped by convention: a
            // global (SA) row is visible to every tenant, a tenant (TA) row only
            // to its own tenant. Tenant-disabled rows hide their files entirely
            // so a disabled library skill cannot be read back through this path.
            var currentTenantIdForFiles = _currentTenantService.CurrentTenantId;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w => w.Id == skillId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return 404 when skill does not exist.
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            if ((skill.Type == ComponentTypeEnum.Platform &&
                !(skill.IsGlobal || skill.TenantId == currentTenantIdForFiles)) ||
                IsCustomSkillOutsideCallerScope(skill))
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            if (skill.Type == ComponentTypeEnum.Platform)
            {
                var isTenantDisabledForFiles = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForFiles && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();

                if (isTenantDisabledForFiles)
                {
                    serviceResponse.Message = "Skill not found";
                    serviceResponse.StatusCode = 404;
                    return serviceResponse;
                }
            }

            // Platform skills visible to the tenant are viewable by all its users,
            // so skip the access check. For other skill types, verify the current
            // user has view access.
            if (skill.Type != ComponentTypeEnum.Platform)
            {
                var (canView, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                    _userId,
                    skill.Id,
                    ResourceTypeEnum.Skill,
                    skill.CreatedByUserId,
                    skill.IsTenantWideAccess,
                    new[]
                    {
                        ResourceAccessTypeEnum.Owner,
                        ResourceAccessTypeEnum.View,
                        ResourceAccessTypeEnum.Edit,
                    });

                if (!canView)
                {
                    serviceResponse.Message = "You do not have permission to view this skill";
                    return serviceResponse;
                }
            }

            // Load file metadata only (never the stored content) so list responses stay small.
            var files = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.SkillId == skillId)
                .IgnoreQueryFilters()
                .OrderBy(i => i.FileName)
                .Select(f => new SkillFileDto
                {
                    Id = f.Id,
                    SkillId = f.SkillId,
                    FileName = f.FileName,
                    FileType = f.FileType,
                    IsRunnable = f.IsRunnable,
                    RunnablePackages = f.RunnablePackages,
                    RunnableTimeoutSeconds = f.RunnableTimeoutSeconds,
                    Content = null,
                    CreatedBy = f.CreatedByUser != null
                        ? f.CreatedByUser.FirstName + " " + f.CreatedByUser.LastName
                        : null,
                    CreatedOn = f.CreatedOn,
                })
                .ToListAsync();

            serviceResponse.Update("Skill files retrieved successfully", 200, files);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving files for skill {SkillId} and user {UserId}", skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Retrieves a single skill file, including its content, by its ID.
    /// </summary>
    public async Task<ServiceResponse<SkillFileDto>> GetSkillFileAsync(Guid skillId, Guid fileId)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<SkillFileDto>.Create("Failed to retrieve skill file. Please try again", 404);

        try
        {
            // Validate the provided skill and file IDs.
            if (skillId == Guid.Empty || fileId == Guid.Empty)
            {
                serviceResponse.Message = "Valid skill ID and file ID are required";
                return serviceResponse;
            }

            // Retrieve the skill and verify access.
            // IMPORTANT NOTE: platform rows are tenant-scoped by convention: a
            // global (SA) row is visible to every tenant, a tenant (TA) row only
            // to its own tenant. Tenant-disabled rows hide their files entirely
            // so a disabled library skill cannot be read back through this path.
            var currentTenantIdForFile = _currentTenantService.CurrentTenantId;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w => w.Id == skillId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return 404 when skill does not exist.
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                return serviceResponse;
            }

            if ((skill.Type == ComponentTypeEnum.Platform &&
                !(skill.IsGlobal || skill.TenantId == currentTenantIdForFile)) ||
                IsCustomSkillOutsideCallerScope(skill))
            {
                serviceResponse.Message = "Skill not found";
                return serviceResponse;
            }

            if (skill.Type == ComponentTypeEnum.Platform)
            {
                var isTenantDisabledForFile = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForFile && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();

                if (isTenantDisabledForFile)
                {
                    serviceResponse.Message = "Skill not found";
                    return serviceResponse;
                }
            }

            // Platform skills visible to the tenant are viewable by all its users,
            // so skip the access check. For other skill types, verify the current
            // user has view access.
            if (skill.Type != ComponentTypeEnum.Platform)
            {
                var (canView, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                    _userId,
                    skill.Id,
                    ResourceTypeEnum.Skill,
                    skill.CreatedByUserId,
                    skill.IsTenantWideAccess,
                    new[]
                    {
                        ResourceAccessTypeEnum.Owner,
                        ResourceAccessTypeEnum.View,
                        ResourceAccessTypeEnum.Edit,
                    });

                if (!canView)
                {
                    serviceResponse.Message = "You do not have permission to view this skill";
                    return serviceResponse;
                }
            }

            // Load the requested file with its content and creator information.
            var file = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.Id == fileId && w.SkillId == skillId)
                .Include(i => i.CreatedByUser)
                .IgnoreAutoIncludes()
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return 404 when the file does not exist under the skill.
            if (file == null)
            {
                serviceResponse.Message = "Skill file not found";
                return serviceResponse;
            }

            serviceResponse.Update("Skill file retrieved successfully", 200, file.Adapt<SkillFileDto>());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving file {FileId} for skill {SkillId} and user {UserId}", fileId, skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Registers a file under a specific skill.
    /// </summary>
    public async Task<ServiceResponse<SkillFileDto>> RegisterSkillFileAsync(Guid skillId, RegisterSkillFileDto registerSkillFileDto)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<SkillFileDto>.Create("Failed to register skill file. Please try again", 400);

        try
        {
            // Block registering skill files while in the PROD environment.
            var prodBlock = CreateResourceGuard.Validate<SkillFileDto>(
                _currentTenantService.CurrentEnvType,
                "skill file");
            if (prodBlock != null)
            {
                return prodBlock;
            }

            // Normalize DTO string properties before validation and persistence.
            registerSkillFileDto = TrimDtoStringPropsUtil.TrimDtoStringProps(registerSkillFileDto);

            // Validate the provided skill ID.
            if (skillId == Guid.Empty)
            {
                serviceResponse.Message = "A valid skill ID is required to register a file";
                return serviceResponse;
            }

            // Validate that file name is provided.
            if (string.IsNullOrWhiteSpace(registerSkillFileDto.FileName))
            {
                serviceResponse.Message = "File name is required";
                return serviceResponse;
            }

            // Validate that file content is provided.
            if (registerSkillFileDto.Content == null)
            {
                serviceResponse.Message = "File content is required";
                return serviceResponse;
            }

            if (!SkillRegistryHelpers.IsSafeRelativeFilePath(registerSkillFileDto.FileName))
            {
                serviceResponse.Message = "Invalid file path; use a relative forward-slash path with no '.' or '..' segments, no Windows-invalid characters, reserved names, or trailing dots and spaces (max 255 characters)";
                return serviceResponse;
            }
            var filePath = registerSkillFileDto.FileName;

            // Retrieve the skill and verify edit access.
            // IMPORTANT NOTE: platform rows are tenant-scoped by convention, so bypass the tenant/space filter and check visibility explicitly.
            var currentTenantIdForRegister = _currentTenantService.CurrentTenantId;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w => w.Id == skillId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return 404 when skill does not exist.
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                return serviceResponse;
            }

            // IMPORTANT NOTE: a library row is visible only when global or owned by the caller tenant.
            if ((skill.Type == ComponentTypeEnum.Platform &&
                !(skill.IsGlobal || skill.TenantId == currentTenantIdForRegister)) ||
                IsCustomSkillOutsideCallerScope(skill))
            {
                serviceResponse.Message = "Skill not found";
                return serviceResponse;
            }

            // IMPORTANT NOTE: a tenant-disabled library skill hides its files, so writes through this path read as missing.
            if (skill.Type == ComponentTypeEnum.Platform)
            {
                var isTenantDisabledForRegister = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForRegister && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();

                if (isTenantDisabledForRegister)
                {
                    serviceResponse.Message = "Skill not found";
                    return serviceResponse;
                }
            }

            // Prevent writing a child file to a PROD skill even if the request environment was spoofed.
            var parentProdBlock = ChildResourceGuard.ValidateWrite<SkillFileDto>(skill.EnvType, "skill file");
            if (parentProdBlock != null)
            {
                return parentProdBlock;
            }

            // Verify the current user has edit access to the skill.
            var (canEdit, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _userId,
                skill.Id,
                ResourceTypeEnum.Skill,
                skill.CreatedByUserId,
                skill.IsTenantWideAccess && skill.Type != ComponentTypeEnum.Platform,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.Edit,
                }
            );

            // Return forbidden when user lacks edit permission.
            if (!canEdit || LacksLibraryWriteRole(skill))
            {
                serviceResponse.Message = "You do not have permission to add files to this skill";
                return serviceResponse;
            }

            var normalizedFilePath = filePath.ToLowerInvariant();
            var duplicate = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.SkillId == skillId && w.FileName.ToLower() == normalizedFilePath)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (duplicate != null)
            {
                serviceResponse.Message = $"A file named '{filePath}' already exists in this skill";
                serviceResponse.StatusCode = 409;
                return serviceResponse;
            }

            // Derive the file type from the file name extension; fall back to an explicitly
            // provided value only when the extension is unknown.
            var fileType = InferFileType(filePath)
                ?? (string.IsNullOrWhiteSpace(registerSkillFileDto.FileType) ? null : registerSkillFileDto.FileType);

            // Build new skill file entity from the DTO.
            var skillFile = new SkillFile
            {
                Id = Guid.NewGuid(),
                TenantId = _currentTenantService.CurrentTenantId,
                SkillId = skillId,
                FileName = filePath,
                Content = registerSkillFileDto.Content,
                FileType = fileType,
                IsRunnable = filePath.EndsWith(".py", StringComparison.OrdinalIgnoreCase) && !LacksSkillScriptRole(),
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
                CreatedOn = DateTimeOffset.UtcNow,
                LastModifiedOn = DateTimeOffset.UtcNow,
                IsDisabled = false
            };

            // Persist new skill file.
            await _unitOfWork.SkillFileRepo.InsertAsync(skillFile);
            await _unitOfWork.SaveAsync();

            // Reload file with creator information for the response.
            var createdFile = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.Id == skillFile.Id)
                .Include(i => i.CreatedByUser)
                .FirstOrDefaultAsync();

            // Return metadata only; the caller already holds the content it uploaded.
            var resultDto = (createdFile ?? skillFile).Adapt<SkillFileDto>();
            resultDto.Content = null;

            serviceResponse.Update("Skill file registered successfully", 201, resultDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error registering file for skill {SkillId} and user {UserId}", skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Marks a skill file runnable or not, with the packages and timeout it needs.
    /// </summary>
    public async Task<ServiceResponse<SkillFileDto>> UpdateSkillFileRunnableAsync(Guid skillId, Guid fileId, UpdateSkillFileRunnableDto updateSkillFileRunnableDto)
    {
        var serviceResponse = ServiceResponse<SkillFileDto>.Create("Failed to update skill file. Please try again", 400);

        try
        {
            var prodBlock = CreateResourceGuard.Validate<SkillFileDto>(
                _currentTenantService.CurrentEnvType,
                "skill file");
            if (prodBlock != null)
            {
                return prodBlock;
            }

            updateSkillFileRunnableDto = TrimDtoStringPropsUtil.TrimDtoStringProps(updateSkillFileRunnableDto);

            if (skillId == Guid.Empty || fileId == Guid.Empty)
            {
                serviceResponse.Message = "Valid skill ID and file ID are required";
                return serviceResponse;
            }

            // IMPORTANT NOTE: platform rows are tenant-scoped by convention, so bypass the tenant/space filter and check visibility explicitly.
            var currentTenantIdForRunnable = _currentTenantService.CurrentTenantId;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w => w.Id == skillId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            // IMPORTANT NOTE: a library row is visible only when global or owned by the caller tenant.
            if ((skill.Type == ComponentTypeEnum.Platform &&
                !(skill.IsGlobal || skill.TenantId == currentTenantIdForRunnable)) ||
                IsCustomSkillOutsideCallerScope(skill))
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            // IMPORTANT NOTE: a tenant-disabled library skill hides its files, so writes through this path read as missing.
            if (skill.Type == ComponentTypeEnum.Platform)
            {
                var isTenantDisabledForRunnable = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForRunnable && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();

                if (isTenantDisabledForRunnable)
                {
                    serviceResponse.Message = "Skill not found";
                    serviceResponse.StatusCode = 404;
                    return serviceResponse;
                }
            }

            var parentProdBlock = ChildResourceGuard.ValidateWrite<SkillFileDto>(skill.EnvType, "skill file");
            if (parentProdBlock != null)
            {
                return parentProdBlock;
            }

            var (canEdit, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _userId,
                skill.Id,
                ResourceTypeEnum.Skill,
                skill.CreatedByUserId,
                skill.IsTenantWideAccess && skill.Type != ComponentTypeEnum.Platform,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.Edit,
                }
            );

            if (!canEdit)
            {
                serviceResponse.Message = "You do not have permission to update this skill file";
                serviceResponse.StatusCode = 403;
                return serviceResponse;
            }

            if (LacksSkillScriptRole() || LacksLibraryWriteRole(skill))
            {
                serviceResponse.Message = "Only super admins, tenant admins and orchestration managers can mark a skill file runnable";
                serviceResponse.StatusCode = 403;
                return serviceResponse;
            }

            var skillFile = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.Id == fileId && w.SkillId == skillId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (skillFile == null)
            {
                serviceResponse.Message = "Skill file not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            var packages = (updateSkillFileRunnableDto.RunnablePackages ?? string.Empty)
                .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                .Distinct(StringComparer.OrdinalIgnoreCase)
                .ToList();

            if (updateSkillFileRunnableDto.IsRunnable)
            {
                var isPython = string.Equals(Path.GetExtension(skillFile.FileName), ".py", StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(skillFile.FileType, "Python", StringComparison.OrdinalIgnoreCase);
                if (!isPython)
                {
                    serviceResponse.Message = "Only a Python script can be marked runnable";
                    return serviceResponse;
                }

                var allowedPackages = (_skillScriptConfig.AllowedPackages ?? []).ToHashSet(StringComparer.OrdinalIgnoreCase);
                var unknownPackages = packages.Where(package => !allowedPackages.Contains(package)).ToList();
                if (unknownPackages.Count > 0)
                {
                    serviceResponse.Message = $"These packages are not installed in the sandbox: {string.Join(", ", unknownPackages)}";
                    return serviceResponse;
                }

                var maxTimeoutSeconds = _skillScriptConfig.MaxTimeoutSeconds;
                if (updateSkillFileRunnableDto.RunnableTimeoutSeconds is not int timeoutSeconds ||
                    timeoutSeconds < 1 ||
                    timeoutSeconds > maxTimeoutSeconds)
                {
                    serviceResponse.Message = $"The timeout must be between 1 and {maxTimeoutSeconds} seconds";
                    return serviceResponse;
                }
            }

            skillFile.IsRunnable = updateSkillFileRunnableDto.IsRunnable;
            skillFile.RunnablePackages = updateSkillFileRunnableDto.IsRunnable && packages.Count > 0
                ? string.Join(", ", packages)
                : null;
            skillFile.RunnableTimeoutSeconds = updateSkillFileRunnableDto.IsRunnable
                ? updateSkillFileRunnableDto.RunnableTimeoutSeconds
                : null;
            skillFile.LastModifiedByUserId = _userId;
            skillFile.LastModifiedOn = DateTimeOffset.UtcNow;

            _unitOfWork.SkillFileRepo.Update(skillFile);
            await _unitOfWork.SaveAsync();

            var updatedFile = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.Id == skillFile.Id)
                .Include(i => i.CreatedByUser)
                .IgnoreAutoIncludes()
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            var resultDto = (updatedFile ?? skillFile).Adapt<SkillFileDto>();
            resultDto.Content = null;

            serviceResponse.Update("Skill file runnable state updated", 200, resultDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error updating runnable state for skill file {FileId} of skill {SkillId} and user {UserId}", fileId, skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Deletes a file from a skill.
    /// </summary>
    public async Task<ServiceResponse<bool>> DeleteSkillFileAsync(Guid skillId, Guid fileId)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete skill file. Please try again", 400, false);

        try
        {
            // Validate the provided skill and file IDs.
            if (skillId == Guid.Empty || fileId == Guid.Empty)
            {
                serviceResponse.Message = "Valid skill ID and file ID are required";
                return serviceResponse;
            }

            // Retrieve the skill and verify edit access.
            // IMPORTANT NOTE: platform rows are tenant-scoped by convention, so bypass the tenant/space filter and check visibility explicitly.
            var currentTenantIdForDeleteFile = _currentTenantService.CurrentTenantId;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w => w.Id == skillId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return 404 when skill does not exist.
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            // IMPORTANT NOTE: a library row is visible only when global or owned by the caller tenant.
            if ((skill.Type == ComponentTypeEnum.Platform &&
                !(skill.IsGlobal || skill.TenantId == currentTenantIdForDeleteFile)) ||
                IsCustomSkillOutsideCallerScope(skill))
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            // IMPORTANT NOTE: a tenant-disabled library skill hides its files, so writes through this path read as missing.
            if (skill.Type == ComponentTypeEnum.Platform)
            {
                var isTenantDisabledForDeleteFile = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForDeleteFile && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();

                if (isTenantDisabledForDeleteFile)
                {
                    serviceResponse.Message = "Skill not found";
                    serviceResponse.StatusCode = 404;
                    return serviceResponse;
                }
            }

            // Prevent deleting child files from a PROD skill.
            var parentProdBlock = ChildResourceGuard.ValidateDelete<bool>(skill.EnvType, "skill file");
            if (parentProdBlock != null)
            {
                return parentProdBlock;
            }

            // Verify the current user has edit access to the skill.
            var (canEdit, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _userId,
                skill.Id,
                ResourceTypeEnum.Skill,
                skill.CreatedByUserId,
                skill.IsTenantWideAccess && skill.Type != ComponentTypeEnum.Platform,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.Edit,
                }
            );

            // Return forbidden when user lacks edit permission.
            if (!canEdit || LacksLibraryWriteRole(skill))
            {
                serviceResponse.Message = "You do not have permission to delete files from this skill";
                return serviceResponse;
            }

            // Load the specific file linked to the skill.
            var skillFile = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.Id == fileId && w.SkillId == skillId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return 404 when file does not exist under the skill.
            if (skillFile == null)
            {
                serviceResponse.Message = "Skill file not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            // Delete file and save changes.
            _unitOfWork.SkillFileRepo.Delete(skillFile);
            await _unitOfWork.SaveAsync();

            serviceResponse.Update("Skill file deleted successfully", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error deleting skill file {FileId} for skill {SkillId} and user {UserId}", fileId, skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Downloads all files for a skill as a zip archive.
    /// </summary>
    public async Task<ServiceResponse<byte[]>> DownloadSkillAsZipAsync(Guid skillId)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<byte[]>.Create("Failed to download skill files. Please try again", 400);

        try
        {
            // Validate the provided skill ID.
            if (skillId == Guid.Empty)
            {
                serviceResponse.Message = "A valid skill ID is required to download files";
                return serviceResponse;
            }

            // Retrieve the skill with its files and verify access.
            // IMPORTANT NOTE: platform rows are tenant-scoped by convention: a
            // global (SA) row is visible to every tenant, a tenant (TA) row only
            // to its own tenant. Tenant-disabled rows hide their files entirely
            // so a disabled library skill cannot be downloaded through this path.
            var currentTenantIdForZip = _currentTenantService.CurrentTenantId;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w => w.Id == skillId)
                .Include(i => i.Files)
                .IgnoreAutoIncludes()
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return 404 when skill does not exist.
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            if ((skill.Type == ComponentTypeEnum.Platform &&
                !(skill.IsGlobal || skill.TenantId == currentTenantIdForZip)) ||
                IsCustomSkillOutsideCallerScope(skill))
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            if (skill.Type == ComponentTypeEnum.Platform)
            {
                var isTenantDisabledForZip = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForZip && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();

                if (isTenantDisabledForZip)
                {
                    serviceResponse.Message = "Skill not found";
                    serviceResponse.StatusCode = 404;
                    return serviceResponse;
                }
            }

            // Platform skills visible to the tenant are downloadable by all its
            // users, so skip the access check. For other skill types, verify the
            // current user has view access.
            if (skill.Type != ComponentTypeEnum.Platform)
            {
                var (canView, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                    _userId,
                    skill.Id,
                    ResourceTypeEnum.Skill,
                    skill.CreatedByUserId,
                    skill.IsTenantWideAccess,
                    new[]
                    {
                        ResourceAccessTypeEnum.Owner,
                        ResourceAccessTypeEnum.View,
                        ResourceAccessTypeEnum.Edit,
                    }
                );

                // Return forbidden when user lacks view permission.
                if (!canView)
                {
                    serviceResponse.Message = "You do not have permission to download this skill";
                    return serviceResponse;
                }
            }

            // Ensure the skill has files to download.
            if (skill.Files == null || skill.Files.Count == 0)
            {
                serviceResponse.Message = "No files available for this skill";
                return serviceResponse;
            }

            var invalidFile = skill.Files.FirstOrDefault(file =>
                !SkillRegistryHelpers.IsSafeRelativeFilePath(file.FileName));
            if (invalidFile is not null)
            {
                serviceResponse.Message = $"Skill file '{invalidFile.FileName}' has a path that cannot be downloaded";
                return serviceResponse;
            }

            // Build zip archive in memory.
            using var memoryStream = new MemoryStream();
            using (var archive = new System.IO.Compression.ZipArchive(
                memoryStream,
                System.IO.Compression.ZipArchiveMode.Create,
                true))
            {
                // Add each skill file as a zip entry.
                foreach (var file in skill.Files)
                {
                    var entry = archive.CreateEntry(
                        file.FileName,
                        System.IO.Compression.CompressionLevel.Optimal);

                    await using var entryStream = entry.Open();
                    await using var writer = new StreamWriter(entryStream, Encoding.UTF8);
                    await writer.WriteAsync(file.Content ?? string.Empty);
                }
            }
            serviceResponse.Update("Skill files downloaded successfully", 200, memoryStream.ToArray());
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error downloading skill files for skill {SkillId} and user {UserId}", skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Infers a friendly file type from the file extension.
    /// </summary>
    private static string? InferFileType(string fileName)
    {
        return Path.GetExtension(fileName).ToLowerInvariant() switch
        {
            ".md" or ".markdown" => "Markdown",
            ".py" => "Python",
            ".sh" => "Shell",
            ".js" => "JavaScript",
            ".ts" => "TypeScript",
            ".json" => "JSON",
            ".yaml" or ".yml" => "YAML",
            ".txt" => "Text",
            ".csv" => "CSV",
            ".ps1" => "PowerShell",
            _ => null,
        };
    }
}
