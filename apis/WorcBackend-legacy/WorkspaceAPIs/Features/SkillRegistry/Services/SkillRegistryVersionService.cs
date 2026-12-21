namespace WorkspaceAPIs.Services;

/// <summary>
/// Handles browsing and restoring skill versions.
/// </summary>
public class SkillRegistryVersionService : ISkillRegistryVersionService
{
    private readonly ILogger<SkillRegistryVersionService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly Guid _userId;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly IUserManagementGuardService _userManagementGuardService;
    private readonly SkillScriptConfig _skillScriptConfig;
    private readonly ISkillRegistryVersionRecorder _versionRecorder;

    public SkillRegistryVersionService(
        ILogger<SkillRegistryVersionService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService,
        IResourceUserAccessService resourceUserAccessService,
        IUserManagementGuardService userManagementGuardService,
        SkillScriptConfig skillScriptConfig,
        ISkillRegistryVersionRecorder versionRecorder)
    {
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        _logger = logger;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _resourceUserAccessService = resourceUserAccessService;
        _userManagementGuardService = userManagementGuardService;
        _skillScriptConfig = skillScriptConfig;
        _versionRecorder = versionRecorder;
    }

    /// <summary>
    /// Retrieves the metadata list of versions for a skill, newest first.
    /// </summary>
    public async Task<ServiceResponse<IEnumerable<SkillVersionDto>>> GetSkillVersionsAsync(Guid skillId)
    {
        var serviceResponse = ServiceResponse<IEnumerable<SkillVersionDto>>.Create("Failed to retrieve skill versions. Please try again", 400);

        try
        {
            if (skillId == Guid.Empty)
            {
                serviceResponse.Message = "A valid skill ID is required to retrieve versions";
                return serviceResponse;
            }

            var skill = await FindVisibleSkillAsync(skillId);
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            if (!await CanViewSkillAsync(skill))
            {
                serviceResponse.Message = "You do not have permission to view this skill";
                serviceResponse.StatusCode = 403;
                return serviceResponse;
            }

            var versions = await _unitOfWork.SkillVersionRepo
                .GetByConditionAsync(version => version.SkillId == skillId)
                .IgnoreQueryFilters()
                .OrderByDescending(version => version.VersionNumber)
                .Select(version => new SkillVersionDto
                {
                    Id = version.Id,
                    SkillId = version.SkillId,
                    VersionNumber = version.VersionNumber,
                    ChangeSummary = version.ChangeSummary,
                    IsCurrent = version.IsCurrent,
                    CreatedBy = version.CreatedByUser != null
                        ? version.CreatedByUser.FirstName + " " + version.CreatedByUser.LastName
                        : null,
                    CreatedOn = version.CreatedOn,
                })
                .ToListAsync();

            serviceResponse.Update("Skill versions retrieved successfully", 200, versions);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving versions for skill {SkillId} and user {UserId}", skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Retrieves one skill version including its captured metadata and files.
    /// </summary>
    public async Task<ServiceResponse<SkillVersionDetailDto>> GetSkillVersionAsync(Guid skillId, Guid versionId)
    {
        var serviceResponse = ServiceResponse<SkillVersionDetailDto>.Create("Failed to retrieve skill version. Please try again", 400);

        try
        {
            if (skillId == Guid.Empty || versionId == Guid.Empty)
            {
                serviceResponse.Message = "Valid skill ID and version ID are required";
                return serviceResponse;
            }

            var skill = await FindVisibleSkillAsync(skillId);
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            if (!await CanViewSkillAsync(skill))
            {
                serviceResponse.Message = "You do not have permission to view this skill";
                serviceResponse.StatusCode = 403;
                return serviceResponse;
            }

            var version = await _unitOfWork.SkillVersionRepo
                .GetByConditionAsync(candidate => candidate.Id == versionId && candidate.SkillId == skillId)
                .Include(candidate => candidate.CreatedByUser)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (version == null)
            {
                serviceResponse.Message = "Skill version not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            var snapshot = SkillVersionSnapshotHelpers.TryDeserialize(version.SnapshotJson);
            if (snapshot == null)
            {
                serviceResponse.Message = "Skill version snapshot is unreadable";
                serviceResponse.StatusCode = 500;
                return serviceResponse;
            }

            var createdBy = version.CreatedByUser != null
                ? version.CreatedByUser.FirstName + " " + version.CreatedByUser.LastName
                : null;
            serviceResponse.Update("Skill version retrieved successfully", 200, ToDetailDto(version, snapshot, createdBy));
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving version {VersionId} for skill {SkillId} and user {UserId}", versionId, skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Makes a version the current version and restores the live skill and files to its snapshot.
    /// </summary>
    public async Task<ServiceResponse<SkillVersionDetailDto>> MakeSkillVersionCurrentAsync(Guid skillId, Guid versionId)
    {
        var serviceResponse = ServiceResponse<SkillVersionDetailDto>.Create("Failed to change the current skill version. Please try again", 400);

        try
        {
            var prodBlock = CreateResourceGuard.Validate<SkillVersionDetailDto>(
                _currentTenantService.CurrentEnvType,
                "skill version");
            if (prodBlock != null)
                return prodBlock;

            if (skillId == Guid.Empty || versionId == Guid.Empty)
            {
                serviceResponse.Message = "Valid skill ID and version ID are required";
                return serviceResponse;
            }

            var skill = await FindVisibleSkillAsync(skillId);
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                serviceResponse.StatusCode = 404;
                return serviceResponse;
            }

            var parentProdBlock = ChildResourceGuard.ValidateWrite<SkillVersionDetailDto>(skill.EnvType, "skill version");
            if (parentProdBlock != null)
                return parentProdBlock;

            if (!await CanEditSkillAsync(skill))
            {
                serviceResponse.Message = "You do not have permission to change the current version of this skill";
                serviceResponse.StatusCode = 403;
                return serviceResponse;
            }

            ServiceResponse<SkillVersionDetailDto>? earlyExit = null;
            SkillVersionDetailDto? resultDto = null;
            var targetCreatedByUserId = Guid.Empty;

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"skill-version:{skill.Id}");

                var lockedSkill = await _unitOfWork.SkillRepo
                    .GetByConditionAsync(candidate => candidate.Id == skillId)
                    .IgnoreQueryFilters()
                    .FirstOrDefaultAsync();
                if (lockedSkill == null)
                {
                    earlyExit = serviceResponse.Update("Skill not found", 404);
                    return;
                }

                var versions = await _unitOfWork.SkillVersionRepo
                    .GetByConditionAsync(candidate => candidate.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .OrderByDescending(candidate => candidate.VersionNumber)
                    .ToListAsync();

                var targetVersion = versions.FirstOrDefault(candidate => candidate.Id == versionId);
                if (targetVersion == null)
                {
                    earlyExit = serviceResponse.Update("Skill version not found", 404);
                    return;
                }

                if (targetVersion.IsCurrent)
                {
                    earlyExit = serviceResponse.Update("This version is already the current version", 400);
                    return;
                }

                var snapshot = SkillVersionSnapshotHelpers.TryDeserialize(targetVersion.SnapshotJson);
                if (snapshot == null || !IsValidSnapshot(snapshot))
                {
                    earlyExit = serviceResponse.Update("Skill version snapshot is invalid", 400);
                    return;
                }

                var nameError = await _versionRecorder.ValidateVersionNameAsync(lockedSkill, snapshot.Name);
                if (nameError != null)
                {
                    earlyExit = serviceResponse.Update(nameError, 400);
                    return;
                }

                var liveFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(file => file.SkillId == skillId)
                    .IgnoreQueryFilters()
                    .ToListAsync();

                var runnableError = ValidateSnapshotRunnableSettings(snapshot);
                if (runnableError != null)
                {
                    earlyExit = serviceResponse.Update(runnableError, 400);
                    return;
                }

                if (SnapshotChangesScriptSettings(snapshot, liveFiles) && LacksSkillScriptRole())
                {
                    earlyExit = serviceResponse.Update(
                        "Only super admins, tenant admins and orchestration managers can change runnable script settings",
                        403);
                    return;
                }

                var now = DateTimeOffset.UtcNow;
                var oldName = lockedSkill.Name;
                var isGlobalLibrary = lockedSkill.Type == ComponentTypeEnum.Platform && lockedSkill.IsGlobal;
                var nameChanged = !isGlobalLibrary &&
                                  !string.Equals(lockedSkill.Name, snapshot.Name, StringComparison.Ordinal);

                if (nameChanged)
                    lockedSkill.Name = snapshot.Name;
                lockedSkill.Description = snapshot.Description;
                lockedSkill.LastModifiedByUserId = _userId;
                lockedSkill.LastModifiedOn = now;
                _unitOfWork.SkillRepo.Update(lockedSkill);

                if (nameChanged)
                    await _versionRecorder.RewriteSkillReferencesAsync(lockedSkill, oldName, snapshot.Name);

                await ApplySnapshotFilesAsync(lockedSkill, snapshot, liveFiles, now);

                var currentVersion = versions.FirstOrDefault(candidate => candidate.IsCurrent);
                if (currentVersion != null)
                {
                    currentVersion.IsCurrent = false;
                    _unitOfWork.SkillVersionRepo.Update(currentVersion);
                    await _unitOfWork.SaveAsync();
                }

                targetVersion.IsCurrent = true;
                _unitOfWork.SkillVersionRepo.Update(targetVersion);
                await _unitOfWork.SaveAsync();

                targetCreatedByUserId = targetVersion.CreatedByUserId;
                resultDto = ToDetailDto(targetVersion, snapshot);
            });

            if (earlyExit != null)
                return earlyExit;

            var targetCreatedByUser = await _unitOfWork.WorkspaceUserRepo
                .GetByConditionAsync(user => user.Id == targetCreatedByUserId)
                .FirstOrDefaultAsync();
            if (targetCreatedByUser != null)
                resultDto!.CreatedBy = targetCreatedByUser.FirstName + " " + targetCreatedByUser.LastName;

            serviceResponse.Update("Skill version made current", 200, resultDto!);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error making version {VersionId} current for skill {SkillId} and user {UserId}", versionId, skillId, _userId);
        }

        return serviceResponse;
    }

    private async Task ApplySnapshotFilesAsync(
        Skill skill,
        SkillVersionSnapshot snapshot,
        List<SkillFile> liveFiles,
        DateTimeOffset now)
    {
        var liveFilesByPath = new Dictionary<string, SkillFile>(StringComparer.OrdinalIgnoreCase);
        foreach (var liveFile in liveFiles)
            liveFilesByPath[liveFile.FileName] = liveFile;

        var tenantId = skill.TenantId != Guid.Empty ? skill.TenantId : _currentTenantService.CurrentTenantId;

        foreach (var snapshotFile in snapshot.Files)
        {
            if (liveFilesByPath.Remove(snapshotFile.FileName, out var liveFile))
            {
                var changed = !string.Equals(liveFile.FileName, snapshotFile.FileName, StringComparison.Ordinal) ||
                              !string.Equals(liveFile.Content, snapshotFile.Content, StringComparison.Ordinal) ||
                              !string.Equals(liveFile.FileType, snapshotFile.FileType, StringComparison.Ordinal) ||
                              liveFile.IsRunnable != snapshotFile.IsRunnable ||
                              !string.Equals(liveFile.RunnablePackages, snapshotFile.RunnablePackages, StringComparison.Ordinal) ||
                              liveFile.RunnableTimeoutSeconds != snapshotFile.RunnableTimeoutSeconds;
                if (!changed)
                    continue;

                liveFile.FileName = snapshotFile.FileName;
                liveFile.Content = snapshotFile.Content;
                liveFile.FileType = snapshotFile.FileType;
                liveFile.IsRunnable = snapshotFile.IsRunnable;
                liveFile.RunnablePackages = snapshotFile.RunnablePackages;
                liveFile.RunnableTimeoutSeconds = snapshotFile.RunnableTimeoutSeconds;
                liveFile.LastModifiedByUserId = _userId;
                liveFile.LastModifiedOn = now;
                _unitOfWork.SkillFileRepo.Update(liveFile);
                continue;
            }

            await _unitOfWork.SkillFileRepo.InsertAsync(new SkillFile
            {
                Id = Guid.NewGuid(),
                TenantId = tenantId,
                SpaceId = skill.SpaceId,
                SkillId = skill.Id,
                FileName = snapshotFile.FileName,
                Content = snapshotFile.Content,
                FileType = snapshotFile.FileType,
                IsRunnable = snapshotFile.IsRunnable,
                RunnablePackages = snapshotFile.RunnablePackages,
                RunnableTimeoutSeconds = snapshotFile.RunnableTimeoutSeconds,
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
                CreatedOn = now,
                LastModifiedOn = now,
                IsDisabled = false,
            });
        }

        foreach (var removedFile in liveFilesByPath.Values)
            _unitOfWork.SkillFileRepo.Delete(removedFile);
    }

    private static bool IsValidSnapshot(SkillVersionSnapshot snapshot)
    {
        if (string.IsNullOrWhiteSpace(snapshot.Name) || snapshot.Files == null)
            return false;

        if (snapshot.Files.Count > SkillRegistryHelpers.MaxSkillFiles)
            return false;

        var seenPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        long totalBytes = 0;
        foreach (var file in snapshot.Files)
        {
            if (file == null || !SkillRegistryHelpers.IsSafeRelativeFilePath(file.FileName) || file.Content == null)
                return false;

            if (!seenPaths.Add(file.FileName))
                return false;

            var fileBytes = SkillRegistryHelpers.GetUtf8ByteCount(file.Content);
            if (fileBytes > SkillRegistryHelpers.MaxSkillFileBytes)
                return false;

            totalBytes += fileBytes;
            if (totalBytes > SkillRegistryHelpers.MaxSkillTotalBytes)
                return false;
        }

        return true;
    }

    private static SkillVersionDetailDto ToDetailDto(
        SkillVersion version,
        SkillVersionSnapshot snapshot,
        string? createdBy = null)
    {
        return new SkillVersionDetailDto
        {
            Id = version.Id,
            SkillId = version.SkillId,
            VersionNumber = version.VersionNumber,
            ChangeSummary = version.ChangeSummary,
            IsCurrent = version.IsCurrent,
            CreatedBy = createdBy,
            CreatedOn = version.CreatedOn,
            Name = snapshot.Name,
            Description = snapshot.Description,
            Files = snapshot.Files.Select(file => new SkillVersionFileDto
            {
                FileName = file.FileName,
                Content = file.Content,
                FileType = file.FileType,
                IsRunnable = file.IsRunnable,
                RunnablePackages = file.RunnablePackages,
                RunnableTimeoutSeconds = file.RunnableTimeoutSeconds,
            }).ToList(),
        };
    }

    private async Task<Skill?> FindVisibleSkillAsync(Guid skillId)
    {
        // IMPORTANT NOTE: platform rows are tenant-scoped by convention, so bypass the tenant/space filter and check visibility explicitly.
        var currentTenantId = _currentTenantService.CurrentTenantId;
        var skill = await _unitOfWork.SkillRepo
            .GetByConditionAsync(w => w.Id == skillId)
            .IgnoreQueryFilters()
            .FirstOrDefaultAsync();

        if (skill == null)
            return null;

        if ((skill.Type == ComponentTypeEnum.Platform &&
            !(skill.IsGlobal || skill.TenantId == currentTenantId)) ||
            IsCustomSkillOutsideCallerScope(skill))
        {
            return null;
        }

        // IMPORTANT NOTE: a tenant-disabled library skill hides its versions, so reads through this path behave as missing.
        if (skill.Type == ComponentTypeEnum.Platform)
        {
            var isTenantDisabled = await _unitOfWork.TenantSkillRepo
                .GetByConditionAsync(w => w.TenantId == currentTenantId && w.SkillId == skill.Id)
                .IgnoreQueryFilters()
                .AnyAsync();
            if (isTenantDisabled || LibrarySkillVisibility.IsHiddenFrom(skill, _userManagementGuardService))
                return null;
        }

        return skill;
    }

    private async Task<bool> CanViewSkillAsync(Skill skill)
    {
        if (skill.Type == ComponentTypeEnum.Platform)
            return true;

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
        return canView;
    }

    private async Task<bool> CanEditSkillAsync(Skill skill)
    {
        // IMPORTANT NOTE: tenant-wide access grants View only, and GetResourceAccessAsync returns
        // success for it whatever levels are asked, so it is not passed here.
        var (canEdit, _) = await _resourceUserAccessService.GetResourceAccessAsync(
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
        return canEdit && !LacksLibraryWriteRole(skill);
    }

    private bool LacksSkillScriptRole() =>
        !(_userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString()) ||
          _userManagementGuardService.HasRole(CustomRolesEnum.TA.ToString()) ||
          _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()));

    private string? ValidateSnapshotRunnableSettings(SkillVersionSnapshot snapshot)
    {
        var allowedPackages = (_skillScriptConfig.AllowedPackages ?? []).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var maxTimeoutSeconds = _skillScriptConfig.MaxTimeoutSeconds;
        foreach (var file in snapshot.Files)
        {
            if (!file.IsRunnable)
                continue;

            var isPython = string.Equals(Path.GetExtension(file.FileName), ".py", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(file.FileType, "Python", StringComparison.OrdinalIgnoreCase);
            if (!isPython)
                return "Only a Python script can be marked runnable";

            var packages = (file.RunnablePackages ?? string.Empty)
                .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                .Distinct(StringComparer.OrdinalIgnoreCase)
                .ToList();
            var unknownPackages = packages.Where(package => !allowedPackages.Contains(package)).ToList();
            if (unknownPackages.Count > 0)
                return $"These packages are not installed in the sandbox: {string.Join(", ", unknownPackages)}";

            if (file.RunnableTimeoutSeconds is not int timeoutSeconds ||
                timeoutSeconds < 1 ||
                timeoutSeconds > maxTimeoutSeconds)
                return $"The timeout must be between 1 and {maxTimeoutSeconds} seconds";
        }

        return null;
    }

    private static bool SnapshotChangesScriptSettings(SkillVersionSnapshot snapshot, IEnumerable<SkillFile> liveFiles)
    {
        var liveFilesByPath = new Dictionary<string, SkillFile>(StringComparer.OrdinalIgnoreCase);
        foreach (var liveFile in liveFiles)
            liveFilesByPath[liveFile.FileName] = liveFile;

        foreach (var snapshotFile in snapshot.Files)
        {
            if (!liveFilesByPath.TryGetValue(snapshotFile.FileName, out var liveFile))
            {
                if (snapshotFile.IsRunnable ||
                    snapshotFile.RunnablePackages != null ||
                    snapshotFile.RunnableTimeoutSeconds != null)
                    return true;
                continue;
            }

            if (liveFile.IsRunnable != snapshotFile.IsRunnable ||
                !string.Equals(liveFile.RunnablePackages, snapshotFile.RunnablePackages, StringComparison.Ordinal) ||
                liveFile.RunnableTimeoutSeconds != snapshotFile.RunnableTimeoutSeconds)
                return true;
        }

        return false;
    }

    private bool LacksLibraryWriteRole(Skill skill)
    {
        if (skill.Type != ComponentTypeEnum.Platform)
            return false;

        var isSuperAdmin = _userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString());
        return skill.IsGlobal
            ? !isSuperAdmin
            : !(isSuperAdmin ||
                _userManagementGuardService.HasRole(CustomRolesEnum.TA.ToString()) ||
                _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()));
    }

    private bool IsCustomSkillOutsideCallerScope(Skill skill)
    {
        if (skill.Type == ComponentTypeEnum.Platform)
            return false;

        var currentSpaceId = _currentTenantService.CurrentSpaceId;
        return skill.TenantId != _currentTenantService.CurrentTenantId ||
               (currentSpaceId == Guid.Empty ? skill.SpaceId != null : skill.SpaceId != currentSpaceId);
    }
}
