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
    private readonly ISkillRegistryVersionRecorder _versionRecorder;

    public SkillRegistryFileService(
        ILogger<SkillRegistryFileService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService,
        IResourceUserAccessService resourceUserAccessService,
        IUserManagementGuardService userManagementGuardService,
        SkillScriptConfig skillScriptConfig,
        ISkillRegistryVersionRecorder versionRecorder)
    {
        // Extract current user ID from JWT claim; fallback to empty Guid when missing.
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        _logger = logger;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _resourceUserAccessService = resourceUserAccessService;
        _userManagementGuardService = userManagementGuardService;
        _skillScriptConfig = skillScriptConfig;
        _versionRecorder = versionRecorder;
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

    private Task<(bool HasAccess, ResourceAccessTypeEnum? AccessLevel)> GetEditAccessAsync(Skill skill)
    {
        // IMPORTANT NOTE: tenant-wide access grants View only, and GetResourceAccessAsync returns
        // success for it whatever levels are asked, so it is not passed here.
        return _resourceUserAccessService.GetResourceAccessAsync(
            _userId,
            skill.Id,
            ResourceTypeEnum.Skill,
            skill.CreatedByUserId,
            false,
            new[]
            {
                ResourceAccessTypeEnum.Owner,
                ResourceAccessTypeEnum.Edit,
            });
    }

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

                if (isTenantDisabledForFiles || LibrarySkillVisibility.IsHiddenFrom(skill, _userManagementGuardService))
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

                if (isTenantDisabledForFile || LibrarySkillVisibility.IsHiddenFrom(skill, _userManagementGuardService))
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

            var filePath = registerSkillFileDto.FileName?.Trim() ?? string.Empty;

            // Validate the provided skill ID.
            if (skillId == Guid.Empty)
            {
                serviceResponse.Message = "A valid skill ID is required to register a file";
                return serviceResponse;
            }

            // Validate that file name is provided.
            if (string.IsNullOrWhiteSpace(filePath))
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

            if (!SkillRegistryHelpers.IsSafeRelativeFilePath(filePath))
            {
                serviceResponse.Message = "Invalid file path; use a relative forward-slash path with no '.' or '..' segments, no Windows-invalid characters, reserved names, or trailing dots and spaces (max 255 characters)";
                return serviceResponse;
            }

            var inferredFileType = InferFileType(filePath);
            if (inferredFileType == null)
            {
                serviceResponse.Message = "Unsupported file type. Use Markdown, Python, JavaScript, TypeScript, JSON, YAML, Shell, PowerShell, CSV or plain text";
                return serviceResponse;
            }

            var newContentBytes = SkillRegistryHelpers.GetUtf8ByteCount(registerSkillFileDto.Content);
            if (newContentBytes > SkillRegistryHelpers.MaxSkillFileBytes)
            {
                serviceResponse.Message = "File content is too large (max 1 MB per file)";
                return serviceResponse;
            }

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
            var (canEdit, _) = await GetEditAccessAsync(skill);

            // Return forbidden when user lacks edit permission.
            if (!canEdit || LacksLibraryWriteRole(skill))
            {
                serviceResponse.Message = "You do not have permission to add files to this skill";
                return serviceResponse;
            }

            var fileType = inferredFileType;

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

            ServiceResponse<SkillFileDto>? earlyExit = null;

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"skill-version:{skillId}");

                var lockedSkill = await _unitOfWork.SkillRepo
                    .GetByConditionAsync(w => w.Id == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedSkill == null)
                {
                    earlyExit = serviceResponse.Update("Skill not found", 404);
                    return;
                }

                var existingFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .ToListAsync();

                var duplicate = existingFiles.FirstOrDefault(file =>
                    string.Equals(file.FileName, filePath, StringComparison.OrdinalIgnoreCase));
                if (duplicate != null)
                {
                    earlyExit = serviceResponse.Update($"A file named '{filePath}' already exists in this skill", 409);
                    return;
                }

                if (existingFiles.Count >= SkillRegistryHelpers.MaxSkillFiles)
                {
                    earlyExit = serviceResponse.Update($"A skill can have at most {SkillRegistryHelpers.MaxSkillFiles} files", 400);
                    return;
                }

                var totalBytes = existingFiles.Sum(file => SkillRegistryHelpers.GetUtf8ByteCount(file.Content)) + newContentBytes;
                if (totalBytes > SkillRegistryHelpers.MaxSkillTotalBytes)
                {
                    earlyExit = serviceResponse.Update("Skill files are too large (max 5 MB total)", 400);
                    return;
                }

                var oldSkillName = lockedSkill.Name;
                if (SkillRegistryHelpers.IsRootSkillMarkdown(filePath))
                {
                    var metadataError = await _versionRecorder.ApplyRootSkillMarkdownMetadataAsync(lockedSkill, registerSkillFileDto.Content);
                    if (metadataError != null)
                    {
                        earlyExit = serviceResponse.Update(metadataError, 400);
                        return;
                    }

                    _unitOfWork.SkillRepo.Update(lockedSkill);
                }

                await _unitOfWork.SkillFileRepo.InsertAsync(skillFile);
                await _unitOfWork.SaveAsync();

                var snapshotFiles = existingFiles.Append(skillFile).ToList();
                var summary = !string.Equals(oldSkillName, lockedSkill.Name, StringComparison.Ordinal)
                    ? "Renamed skill"
                    : $"Added {filePath}";
                await _versionRecorder.RecordSkillVersionAsync(lockedSkill, snapshotFiles, summary);
            });

            if (earlyExit != null)
                return earlyExit;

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
    /// Updates the text content of a skill file.
    /// </summary>
    public async Task<ServiceResponse<SkillFileDto>> UpdateSkillFileAsync(Guid skillId, Guid fileId, UpdateSkillFileDto updateSkillFileDto)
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

            if (skillId == Guid.Empty || fileId == Guid.Empty)
            {
                serviceResponse.Message = "Valid skill ID and file ID are required";
                return serviceResponse;
            }

            if (updateSkillFileDto.Content == null)
            {
                serviceResponse.Message = "File content is required";
                return serviceResponse;
            }

            var newContentBytes = SkillRegistryHelpers.GetUtf8ByteCount(updateSkillFileDto.Content);
            if (newContentBytes > SkillRegistryHelpers.MaxSkillFileBytes)
            {
                serviceResponse.Message = "File content is too large (max 1 MB per file)";
                return serviceResponse;
            }

            // IMPORTANT NOTE: platform rows are tenant-scoped by convention, so bypass the tenant/space filter and check visibility explicitly.
            var currentTenantIdForUpdate = _currentTenantService.CurrentTenantId;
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
                !(skill.IsGlobal || skill.TenantId == currentTenantIdForUpdate)) ||
                IsCustomSkillOutsideCallerScope(skill))
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            // IMPORTANT NOTE: a tenant-disabled library skill hides its files, so writes through this path read as missing.
            if (skill.Type == ComponentTypeEnum.Platform)
            {
                var isTenantDisabledForUpdate = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForUpdate && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();

                if (isTenantDisabledForUpdate)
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

            var (canEdit, _) = await GetEditAccessAsync(skill);

            if (!canEdit || LacksLibraryWriteRole(skill))
            {
                serviceResponse.Message = "You do not have permission to update this skill file";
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

            if (!SkillRegistryHelpers.IsRootSkillMarkdown(skillFile.FileName) &&
                string.Equals(skillFile.Content, updateSkillFileDto.Content, StringComparison.Ordinal))
            {
                var unchangedDto = skillFile.Adapt<SkillFileDto>();
                serviceResponse.Update("Skill file unchanged", 200, unchangedDto);
                return serviceResponse;
            }

            ServiceResponse<SkillFileDto>? earlyExit = null;
            SkillFile? savedFile = null;

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"skill-version:{skillId}");

                var lockedSkill = await _unitOfWork.SkillRepo
                    .GetByConditionAsync(w => w.Id == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedSkill == null)
                {
                    earlyExit = serviceResponse.Update("Skill not found", 404);
                    return;
                }

                var lockedFile = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.Id == fileId && w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedFile == null)
                {
                    earlyExit = serviceResponse.Update("Skill file not found", 404);
                    return;
                }

                var isRootSkillMarkdown = SkillRegistryHelpers.IsRootSkillMarkdown(lockedFile.FileName);
                var contentChanged = !string.Equals(lockedFile.Content, updateSkillFileDto.Content, StringComparison.Ordinal);
                if (!contentChanged && !isRootSkillMarkdown)
                {
                    earlyExit = serviceResponse.Update("Skill file unchanged", 200, lockedFile.Adapt<SkillFileDto>());
                    return;
                }

                if (contentChanged)
                {
                    var existingFiles = await _unitOfWork.SkillFileRepo
                        .GetByConditionAsync(w => w.SkillId == skillId)
                        .IgnoreQueryFilters()
                        .ToListAsync();

                    var totalBytes = existingFiles
                        .Where(file => file.Id != lockedFile.Id)
                        .Sum(file => SkillRegistryHelpers.GetUtf8ByteCount(file.Content)) + newContentBytes;
                    if (totalBytes > SkillRegistryHelpers.MaxSkillTotalBytes)
                    {
                        earlyExit = serviceResponse.Update("Skill files are too large (max 5 MB total)", 400);
                        return;
                    }
                }

                var oldSkillName = lockedSkill.Name;
                var oldSkillDescription = lockedSkill.Description;
                if (isRootSkillMarkdown)
                {
                    var metadataError = await _versionRecorder.ApplyRootSkillMarkdownMetadataAsync(lockedSkill, updateSkillFileDto.Content);
                    if (metadataError != null)
                    {
                        earlyExit = serviceResponse.Update(metadataError, 400);
                        return;
                    }
                }

                var metadataChanged = !string.Equals(oldSkillName, lockedSkill.Name, StringComparison.Ordinal) ||
                                      !string.Equals(oldSkillDescription, lockedSkill.Description, StringComparison.Ordinal);
                if (!contentChanged && !metadataChanged)
                {
                    earlyExit = serviceResponse.Update("Skill file unchanged", 200, lockedFile.Adapt<SkillFileDto>());
                    return;
                }

                if (isRootSkillMarkdown && metadataChanged)
                    _unitOfWork.SkillRepo.Update(lockedSkill);

                if (contentChanged)
                {
                    var now = DateTimeOffset.UtcNow;
                    lockedFile.Content = updateSkillFileDto.Content;
                    lockedFile.LastModifiedByUserId = _userId;
                    lockedFile.LastModifiedOn = now;
                    _unitOfWork.SkillFileRepo.Update(lockedFile);
                }
                await _unitOfWork.SaveAsync();

                var updatedFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .ToListAsync();

                var summary = isRootSkillMarkdown
                    ? !string.Equals(oldSkillName, lockedSkill.Name, StringComparison.Ordinal)
                        ? "Renamed skill"
                        : "Edited SKILL.md"
                    : $"Edited {lockedFile.FileName}";
                await _versionRecorder.RecordSkillVersionAsync(lockedSkill, updatedFiles, summary);
                savedFile = lockedFile;
            });

            if (earlyExit != null)
                return earlyExit;

            var updatedFile = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.Id == savedFile!.Id)
                .Include(i => i.CreatedByUser)
                .IgnoreAutoIncludes()
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            var resultDto = (updatedFile ?? savedFile!).Adapt<SkillFileDto>();
            resultDto.Content = updateSkillFileDto.Content;

            serviceResponse.Update("Skill file updated successfully", 200, resultDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error updating skill file {FileId} for skill {SkillId} and user {UserId}", fileId, skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Renames a skill file path while preserving its content and script settings.
    /// </summary>
    public async Task<ServiceResponse<SkillFileDto>> RenameSkillFileAsync(Guid skillId, Guid fileId, RenameSkillFileDto renameSkillFileDto)
    {
        var serviceResponse = ServiceResponse<SkillFileDto>.Create("Failed to rename skill file. Please try again", 400);

        try
        {
            var prodBlock = CreateResourceGuard.Validate<SkillFileDto>(
                _currentTenantService.CurrentEnvType,
                "skill file");
            if (prodBlock != null)
            {
                return prodBlock;
            }

            if (skillId == Guid.Empty || fileId == Guid.Empty)
            {
                serviceResponse.Message = "Valid skill ID and file ID are required";
                return serviceResponse;
            }

            var newPath = renameSkillFileDto.FileName?.Trim() ?? string.Empty;
            if (string.IsNullOrWhiteSpace(newPath))
            {
                serviceResponse.Message = "File name is required";
                return serviceResponse;
            }

            if (!SkillRegistryHelpers.IsSafeRelativeFilePath(newPath))
            {
                serviceResponse.Message = "Invalid file path; use a relative forward-slash path with no '.' or '..' segments, no Windows-invalid characters, reserved names, or trailing dots and spaces (max 255 characters)";
                return serviceResponse;
            }

            var inferredFileType = InferFileType(newPath);
            if (inferredFileType == null)
            {
                serviceResponse.Message = "Unsupported file type. Use Markdown, Python, JavaScript, TypeScript, JSON, YAML, Shell, PowerShell, CSV or plain text";
                return serviceResponse;
            }

            // IMPORTANT NOTE: platform rows are tenant-scoped by convention, so bypass the tenant/space filter and check visibility explicitly.
            var currentTenantIdForRename = _currentTenantService.CurrentTenantId;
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
                !(skill.IsGlobal || skill.TenantId == currentTenantIdForRename)) ||
                IsCustomSkillOutsideCallerScope(skill))
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            // IMPORTANT NOTE: a tenant-disabled library skill hides its files, so writes through this path read as missing.
            if (skill.Type == ComponentTypeEnum.Platform)
            {
                var isTenantDisabledForRename = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForRename && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();

                if (isTenantDisabledForRename)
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

            var (canEdit, _) = await GetEditAccessAsync(skill);
            if (!canEdit || LacksLibraryWriteRole(skill))
            {
                serviceResponse.Message = "You do not have permission to rename this skill file";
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

            if (SkillRegistryHelpers.IsRootSkillMarkdown(skillFile.FileName))
            {
                serviceResponse.Message = "Root SKILL.md cannot be renamed";
                return serviceResponse;
            }

            if (SkillRegistryHelpers.IsRootSkillMarkdown(newPath))
            {
                serviceResponse.Message = "Another file cannot be renamed to root SKILL.md";
                return serviceResponse;
            }

            if (skillFile.IsRunnable &&
                !string.Equals(Path.GetExtension(newPath), ".py", StringComparison.OrdinalIgnoreCase))
            {
                serviceResponse.Message = "A runnable script must keep a .py extension";
                return serviceResponse;
            }

            if (string.Equals(skillFile.FileName, newPath, StringComparison.Ordinal))
            {
                var unchangedDto = skillFile.Adapt<SkillFileDto>();
                unchangedDto.Content = null;
                serviceResponse.Update("Skill file name unchanged", 200, unchangedDto);
                return serviceResponse;
            }

            ServiceResponse<SkillFileDto>? earlyExit = null;
            SkillFile? savedFile = null;

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"skill-version:{skillId}");

                var lockedSkill = await _unitOfWork.SkillRepo
                    .GetByConditionAsync(w => w.Id == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedSkill == null)
                {
                    earlyExit = serviceResponse.Update("Skill not found", 404);
                    return;
                }

                var lockedFile = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.Id == fileId && w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedFile == null)
                {
                    earlyExit = serviceResponse.Update("Skill file not found", 404);
                    return;
                }

                if (SkillRegistryHelpers.IsRootSkillMarkdown(lockedFile.FileName))
                {
                    earlyExit = serviceResponse.Update("Root SKILL.md cannot be renamed", 400);
                    return;
                }

                if (SkillRegistryHelpers.IsRootSkillMarkdown(newPath))
                {
                    earlyExit = serviceResponse.Update("Another file cannot be renamed to root SKILL.md", 400);
                    return;
                }

                if (lockedFile.IsRunnable &&
                    !string.Equals(Path.GetExtension(newPath), ".py", StringComparison.OrdinalIgnoreCase))
                {
                    earlyExit = serviceResponse.Update("A runnable script must keep a .py extension", 400);
                    return;
                }

                var existingFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .ToListAsync();

                var duplicate = existingFiles.FirstOrDefault(file =>
                    file.Id != fileId &&
                    string.Equals(file.FileName, newPath, StringComparison.OrdinalIgnoreCase));
                if (duplicate != null)
                {
                    earlyExit = serviceResponse.Update($"A file named '{newPath}' already exists in this skill", 409);
                    return;
                }

                var oldPath = lockedFile.FileName;
                if (string.Equals(oldPath, newPath, StringComparison.Ordinal))
                {
                    var unchangedDto = lockedFile.Adapt<SkillFileDto>();
                    unchangedDto.Content = null;
                    earlyExit = serviceResponse.Update("Skill file name unchanged", 200, unchangedDto);
                    return;
                }

                lockedFile.FileName = newPath;
                lockedFile.FileType = inferredFileType;
                lockedFile.LastModifiedByUserId = _userId;
                lockedFile.LastModifiedOn = DateTimeOffset.UtcNow;
                _unitOfWork.SkillFileRepo.Update(lockedFile);
                await _unitOfWork.SaveAsync();

                var updatedFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .ToListAsync();
                await _versionRecorder.RecordSkillVersionAsync(
                    lockedSkill,
                    updatedFiles,
                    $"Renamed {oldPath} to {newPath}");
                savedFile = lockedFile;
            });

            if (earlyExit != null)
                return earlyExit;

            var renamedFile = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.Id == savedFile!.Id)
                .Include(i => i.CreatedByUser)
                .IgnoreAutoIncludes()
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            var resultDto = (renamedFile ?? savedFile!).Adapt<SkillFileDto>();
            resultDto.Content = null;

            serviceResponse.Update("Skill file renamed successfully", 200, resultDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error renaming skill file {FileId} for skill {SkillId} and user {UserId}", fileId, skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Renames a skill folder path, moving every file under it while preserving content and settings.
    /// </summary>
    public async Task<ServiceResponse<IEnumerable<SkillFileDto>>> RenameSkillFolderAsync(Guid skillId, RenameSkillFolderDto renameSkillFolderDto)
    {
        var serviceResponse = ServiceResponse<IEnumerable<SkillFileDto>>.Create("Failed to rename skill folder. Please try again", 400);

        try
        {
            var prodBlock = CreateResourceGuard.Validate<IEnumerable<SkillFileDto>>(
                _currentTenantService.CurrentEnvType,
                "skill file");
            if (prodBlock != null)
            {
                return prodBlock;
            }

            if (skillId == Guid.Empty)
            {
                serviceResponse.Message = "A valid skill ID is required";
                return serviceResponse;
            }

            var oldFolderPath = renameSkillFolderDto.FolderPath?.Trim() ?? string.Empty;
            if (string.IsNullOrWhiteSpace(oldFolderPath))
            {
                serviceResponse.Message = "Folder path is required";
                return serviceResponse;
            }

            var newFolderPath = renameSkillFolderDto.NewFolderPath?.Trim() ?? string.Empty;
            if (string.IsNullOrWhiteSpace(newFolderPath))
            {
                serviceResponse.Message = "New folder path is required";
                return serviceResponse;
            }

            if (!SkillRegistryHelpers.IsSafeRelativeFilePath(oldFolderPath))
            {
                serviceResponse.Message = "Invalid folder path; use a relative forward-slash path with no '.' or '..' segments, no Windows-invalid characters, reserved names, or trailing dots and spaces (max 255 characters)";
                return serviceResponse;
            }

            if (!SkillRegistryHelpers.IsSafeRelativeFilePath(newFolderPath))
            {
                serviceResponse.Message = "Invalid new folder path; use a relative forward-slash path with no '.' or '..' segments, no Windows-invalid characters, reserved names, or trailing dots and spaces (max 255 characters)";
                return serviceResponse;
            }

            // IMPORTANT NOTE: platform rows are tenant-scoped by convention, so bypass the tenant/space filter and check visibility explicitly.
            var currentTenantIdForFolderRename = _currentTenantService.CurrentTenantId;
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
                !(skill.IsGlobal || skill.TenantId == currentTenantIdForFolderRename)) ||
                IsCustomSkillOutsideCallerScope(skill))
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            // IMPORTANT NOTE: a tenant-disabled library skill hides its files, so writes through this path read as missing.
            if (skill.Type == ComponentTypeEnum.Platform)
            {
                var isTenantDisabledForFolderRename = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForFolderRename && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();

                if (isTenantDisabledForFolderRename)
                {
                    serviceResponse.Message = "Skill not found";
                    serviceResponse.StatusCode = 404;
                    return serviceResponse;
                }
            }

            var parentProdBlock = ChildResourceGuard.ValidateWrite<IEnumerable<SkillFileDto>>(skill.EnvType, "skill file");
            if (parentProdBlock != null)
            {
                return parentProdBlock;
            }

            var (canEdit, _) = await GetEditAccessAsync(skill);
            if (!canEdit || LacksLibraryWriteRole(skill))
            {
                serviceResponse.Message = "You do not have permission to rename this skill folder";
                serviceResponse.StatusCode = 403;
                return serviceResponse;
            }

            ServiceResponse<IEnumerable<SkillFileDto>>? earlyExit = null;
            List<SkillFile>? renamedFiles = null;
            var oldSegments = oldFolderPath.Split('/');

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"skill-version:{skillId}");

                var lockedSkill = await _unitOfWork.SkillRepo
                    .GetByConditionAsync(w => w.Id == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedSkill == null)
                {
                    earlyExit = serviceResponse.Update("Skill not found", 404);
                    return;
                }

                var lockedFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .ToListAsync();

                var movedFiles = lockedFiles
                    .Where(file => IsSkillFileInFolder(file.FileName, oldSegments))
                    .ToList();
                if (movedFiles.Count == 0)
                {
                    earlyExit = serviceResponse.Update($"Folder '{oldFolderPath}' was not found", 404);
                    return;
                }

                if (string.Equals(oldFolderPath, newFolderPath, StringComparison.Ordinal))
                {
                    var unchangedDtos = movedFiles.Select(file =>
                    {
                        var dto = file.Adapt<SkillFileDto>();
                        dto.Content = null;
                        return dto;
                    }).ToList();
                    earlyExit = serviceResponse.Update("Skill folder name unchanged", 200, unchangedDtos);
                    return;
                }

                if (newFolderPath.StartsWith(oldFolderPath + "/", StringComparison.OrdinalIgnoreCase))
                {
                    earlyExit = serviceResponse.Update("A folder cannot be moved inside itself", 400);
                    return;
                }

                var movedFileIds = movedFiles.Select(file => file.Id).ToHashSet();
                var targetPrefix = newFolderPath + "/";
                var targetCollision = lockedFiles
                    .Where(file => !movedFileIds.Contains(file.Id))
                    .Any(file =>
                        string.Equals(file.FileName, newFolderPath, StringComparison.OrdinalIgnoreCase) ||
                        file.FileName.StartsWith(targetPrefix, StringComparison.OrdinalIgnoreCase));
                if (targetCollision)
                {
                    earlyExit = serviceResponse.Update(
                        $"A file or folder named '{newFolderPath}' already exists in this skill",
                        409);
                    return;
                }

                var renamedPaths = new Dictionary<Guid, string>();
                foreach (var file in movedFiles)
                {
                    var suffix = GetPathSuffixAfterFolder(file.FileName, oldSegments.Length);
                    var nextFileName = $"{newFolderPath}/{suffix}";
                    if (!SkillRegistryHelpers.IsSafeRelativeFilePath(nextFileName))
                    {
                        earlyExit = serviceResponse.Update(
                            $"Renaming would make file path '{nextFileName}' invalid or longer than 255 characters",
                            400);
                        return;
                    }

                    renamedPaths[file.Id] = nextFileName;
                }

                var now = DateTimeOffset.UtcNow;
                foreach (var file in movedFiles)
                {
                    file.FileName = renamedPaths[file.Id];
                    file.LastModifiedByUserId = _userId;
                    file.LastModifiedOn = now;
                    _unitOfWork.SkillFileRepo.Update(file);
                }
                await _unitOfWork.SaveAsync();

                await _versionRecorder.RecordSkillVersionAsync(
                    lockedSkill,
                    lockedFiles,
                    $"Renamed folder {oldFolderPath} to {newFolderPath}");
                renamedFiles = movedFiles;
            });

            if (earlyExit != null)
                return earlyExit;

            var renamedFileIds = renamedFiles!.Select(file => file.Id).ToList();
            var persistedFiles = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(file => file.SkillId == skillId && renamedFileIds.Contains(file.Id))
                .Include(file => file.CreatedByUser)
                .IgnoreAutoIncludes()
                .IgnoreQueryFilters()
                .ToListAsync();
            var resultSource = persistedFiles.Count > 0 ? persistedFiles : renamedFiles!;
            var resultDtos = resultSource
                .OrderBy(file => file.FileName, StringComparer.OrdinalIgnoreCase)
                .Select(file =>
                {
                    var dto = file.Adapt<SkillFileDto>();
                    dto.Content = null;
                    return dto;
                })
                .ToList();

            serviceResponse.Update("Skill folder renamed successfully", 200, resultDtos);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error renaming skill folder {FolderPath} for skill {SkillId} and user {UserId}", renameSkillFolderDto.FolderPath, skillId, _userId);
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

            var (canEdit, _) = await GetEditAccessAsync(skill);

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

            var newPackages = updateSkillFileRunnableDto.IsRunnable && packages.Count > 0
                ? string.Join(", ", packages)
                : null;
            var newTimeout = updateSkillFileRunnableDto.IsRunnable
                ? updateSkillFileRunnableDto.RunnableTimeoutSeconds
                : null;

            if (skillFile.IsRunnable == updateSkillFileRunnableDto.IsRunnable &&
                string.Equals(skillFile.RunnablePackages, newPackages, StringComparison.Ordinal) &&
                skillFile.RunnableTimeoutSeconds == newTimeout)
            {
                var unchangedDto = skillFile.Adapt<SkillFileDto>();
                unchangedDto.Content = null;
                serviceResponse.Update("Skill file runnable state unchanged", 200, unchangedDto);
                return serviceResponse;
            }

            ServiceResponse<SkillFileDto>? earlyExit = null;
            SkillFile? savedFile = null;

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"skill-version:{skillId}");

                var lockedSkill = await _unitOfWork.SkillRepo
                    .GetByConditionAsync(w => w.Id == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedSkill == null)
                {
                    earlyExit = serviceResponse.Update("Skill not found", 404);
                    return;
                }

                var lockedFile = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.Id == fileId && w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedFile == null)
                {
                    earlyExit = serviceResponse.Update("Skill file not found", 404);
                    return;
                }

                if (updateSkillFileRunnableDto.IsRunnable)
                {
                    var isLockedPython =
                        string.Equals(Path.GetExtension(lockedFile.FileName), ".py", StringComparison.OrdinalIgnoreCase) ||
                        string.Equals(lockedFile.FileType, "Python", StringComparison.OrdinalIgnoreCase);
                    if (!isLockedPython)
                    {
                        earlyExit = serviceResponse.Update("Only a Python script can be marked runnable", 400);
                        return;
                    }
                }

                lockedFile.IsRunnable = updateSkillFileRunnableDto.IsRunnable;
                lockedFile.RunnablePackages = newPackages;
                lockedFile.RunnableTimeoutSeconds = newTimeout;
                lockedFile.LastModifiedByUserId = _userId;
                lockedFile.LastModifiedOn = DateTimeOffset.UtcNow;

                _unitOfWork.SkillFileRepo.Update(lockedFile);
                await _unitOfWork.SaveAsync();

                var skillFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .ToListAsync();
                await _versionRecorder.RecordSkillVersionAsync(
                    lockedSkill,
                    skillFiles,
                    $"Updated script settings for {lockedFile.FileName}");
                savedFile = lockedFile;
            });

            if (earlyExit != null)
                return earlyExit;

            var updatedFile = await _unitOfWork.SkillFileRepo
                .GetByConditionAsync(w => w.Id == savedFile!.Id)
                .Include(i => i.CreatedByUser)
                .IgnoreAutoIncludes()
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            var resultDto = (updatedFile ?? savedFile!).Adapt<SkillFileDto>();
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
            var prodBlock = CreateResourceGuard.Validate<bool>(
                _currentTenantService.CurrentEnvType,
                "skill file");
            if (prodBlock != null)
            {
                return prodBlock;
            }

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
            var (canEdit, _) = await GetEditAccessAsync(skill);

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

            ServiceResponse<bool>? earlyExit = null;

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"skill-version:{skillId}");

                var lockedSkill = await _unitOfWork.SkillRepo
                    .GetByConditionAsync(w => w.Id == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedSkill == null)
                {
                    earlyExit = serviceResponse.Update("Skill not found", 404);
                    return;
                }

                var lockedFile = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.Id == fileId && w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedFile == null)
                {
                    earlyExit = serviceResponse.Update("Skill file not found", 404);
                    return;
                }

                _unitOfWork.SkillFileRepo.Delete(lockedFile);
                await _unitOfWork.SaveAsync();

                var remainingFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(w => w.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .ToListAsync();
                await _versionRecorder.RecordSkillVersionAsync(
                    lockedSkill,
                    remainingFiles,
                    $"Deleted {lockedFile.FileName}");
            });

            if (earlyExit != null)
                return earlyExit;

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

                if (isTenantDisabledForZip || LibrarySkillVisibility.IsHiddenFrom(skill, _userManagementGuardService))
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

    private static bool IsSkillFileInFolder(string fileName, string[] folderSegments)
    {
        var fileSegments = fileName.Split('/');
        if (fileSegments.Length <= folderSegments.Length)
            return false;

        for (var index = 0; index < folderSegments.Length; index++)
        {
            if (!string.Equals(fileSegments[index], folderSegments[index], StringComparison.OrdinalIgnoreCase))
                return false;
        }

        return true;
    }

    private static string GetPathSuffixAfterFolder(string fileName, int folderSegmentCount)
    {
        var fileSegments = fileName.Split('/');
        return string.Join('/', fileSegments.Skip(folderSegmentCount));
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
