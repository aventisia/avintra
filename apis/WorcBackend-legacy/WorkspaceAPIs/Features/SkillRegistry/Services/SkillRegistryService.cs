namespace WorkspaceAPIs.Services;

/// <summary>
/// Represents a service for managing skill registry entries.
/// Handles CRUD operations and business logic for skill management.
/// </summary>
public class SkillRegistryService : ISkillRegistryService
{
    private readonly ILogger<SkillRegistryService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly Guid _userId;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly IResourceFlowAccessService _resourceFlowAccessService;
    private readonly IUserManagementGuardService _userManagementGuardService;
    private readonly IHttpClientFactory _httpClientFactory;
    private readonly ISkillRegistryVersionRecorder _versionRecorder;

    /// <summary>
    /// Validates skill names using the kebab-case convention: lowercase letters and digits,
    /// hyphen-separated segments, with no leading, trailing, or consecutive hyphens.
    /// </summary>
    private static readonly Regex SkillNameRegex = new(@"^[a-z][a-z0-9]*(-[a-z0-9]+)*$", RegexOptions.Compiled);

    public SkillRegistryService(
        ILogger<SkillRegistryService> logger,
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService,
        IResourceUserAccessService resourceUserAccessService,
        IResourceFlowAccessService resourceFlowAccessService,
        IUserManagementGuardService userManagementGuardService,
        IHttpClientFactory httpClientFactory,
        ISkillRegistryVersionRecorder versionRecorder)
    {
        // Extract current user ID from JWT claim; fallback to empty Guid when missing.
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
        _logger = logger;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _resourceUserAccessService = resourceUserAccessService;
        _resourceFlowAccessService = resourceFlowAccessService;
        _userManagementGuardService = userManagementGuardService;
        _httpClientFactory = httpClientFactory;
        _versionRecorder = versionRecorder;
    }

    /// <summary>
    /// Retrieves all skills visible to the current user (personal and shared).
    /// </summary>
    public async Task<ServiceResponse<IEnumerable<SkillDto>>> GetSkillsAsync()
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<IEnumerable<SkillDto>>.Create("Failed to retrieve skills. Please try again", 400);

        try
        {
            // Retrieve IDs and access levels for skills explicitly shared with the current user.
            var resourceAccess = await _resourceUserAccessService.GetAccessibleResourcesWithAccessAsync(
                _userId,
                ResourceTypeEnum.Skill,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.View,
                    ResourceAccessTypeEnum.Edit,
                }
            );

            // Load skills owned by the user plus skills shared with them (explicitly or
            // tenant-wide) in a single query, ordered by most recently created.
            var skills = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.EnvType == _currentTenantService.CurrentEnvType &&
                    (
                        w.CreatedByUserId == _userId ||
                        (w.CreatedByUserId != _userId &&
                            (w.IsTenantWideAccess || resourceAccess.Keys.Contains(w.Id)))
                    )
                )
                .OrderByDescending(o => o.CreatedOn)
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .ToListAsync();

            // Map retrieved skill entities to DTOs, assigning the effective access level:
            // Owner for own skills, the granted level for shared skills, and View for
            // tenant-wide skills without an explicit share.
            var skillDtoList = skills.Select(skill =>
            {
                var skillDto = skill.Adapt<SkillDto>();
                skillDto.AccessLevel = skill.CreatedByUserId == _userId
                    ? ResourceAccessTypeEnum.Personal
                    : resourceAccess.GetValueOrDefault(skill.Id, ResourceAccessTypeEnum.View);
                return skillDto;
            }).ToList();

            // Attach file counts without loading file content.
            var fileCounts = await GetFileCountsAsync(skills.Select(s => s.Id));
            skillDtoList.ForEach(dto => dto.FileCount = fileCounts.GetValueOrDefault(dto.Id, 0));

            serviceResponse.Update("Skills retrieved successfully", 200, skillDtoList);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving skills for user {UserId}", _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Checks if a skill name is available within the current tenant.
    /// </summary>
    public async Task<ServiceResponse<TrueFalseResultDto>> IsSkillNameAvailableAsync(Guid? skillId, CheckAvailabilityDto checkAvailabilityDto)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<TrueFalseResultDto>.Create("Failed to check skill name availability. Please try again", 400);

        try
        {
            // Normalize DTO string properties before validation.
            checkAvailabilityDto = TrimDtoStringPropsUtil.TrimDtoStringProps(checkAvailabilityDto);

            // Validate that a skill name was provided.
            if (string.IsNullOrWhiteSpace(checkAvailabilityDto.UserInput))
            {
                serviceResponse.Data = new TrueFalseResultDto { Result = false };
                serviceResponse.StatusCode = 400;
                serviceResponse.Message = "Skill name is required to check availability";
                return serviceResponse;
            }

            // Validate that the submitted name follows the kebab-case convention.
            if (!SkillNameRegex.IsMatch(checkAvailabilityDto.UserInput))
            {
                serviceResponse.Data = new TrueFalseResultDto { Result = false };
                serviceResponse.StatusCode = 400;
                serviceResponse.Message = "Skill name must contain lowercase letters, numbers and single hyphens only (e.g. pdf-report-generator)";
                return serviceResponse;
            }

            // Normalize input for case-insensitive comparison.
            var normalizedName = checkAvailabilityDto.UserInput.ToLowerInvariant();

            // IMPORTANT NOTE: visible library names block the name too, since Home resolves skills by name.
            var availabilityTenantId = _currentTenantService.CurrentTenantId;
            var availabilityQuery = _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Name.ToLower() == normalizedName &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == availabilityTenantId)
                        ) ||
                        (
                            w.TenantId == availabilityTenantId &&
                            w.EnvType == _currentTenantService.CurrentEnvType
                        )
                    )
                );
            // IMPORTANT NOTE: exclude the caller's own row when checking during an update.
            if (skillId.HasValue)
            {
                var excludedSkillId = skillId.Value;
                availabilityQuery = availabilityQuery.Where(w => w.Id != excludedSkillId);
            }
            var existingSkill = await availabilityQuery
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Determine availability based on whether a matching skill exists.
            var isAvailable = existingSkill == null;

            serviceResponse.Update(
                isAvailable ? "Skill name is available" : "Skill name is already in use",
                200,
                new TrueFalseResultDto { Result = isAvailable }
            );
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error checking skill name availability for user {UserId}", _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Retrieves a skill by its ID if the current user has access.
    /// </summary>
    public async Task<ServiceResponse<SkillDto>> GetSkillByIdAsync(Guid skillId)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<SkillDto>.Create("Failed to retrieve skill. Please try again", 404);

        try
        {
            // Validate the provided skill ID.
            if (skillId == Guid.Empty)
            {
                serviceResponse.Message = "A valid skill ID is required";
                return serviceResponse;
            }

            // Retrieve the skill by ID including its related users and files.
            // IMPORTANT NOTE: platform rows are tenant-scoped by convention, so a
            // tenant (TA) library row is visible only to its own tenant while a
            // global (SA) row is visible to every tenant.
            var currentTenantIdForGet = _currentTenantService.CurrentTenantId;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Id == skillId &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == currentTenantIdForGet)
                        ) ||
                        (
                            w.Type != ComponentTypeEnum.Platform &&
                            w.TenantId == currentTenantIdForGet &&
                            w.EnvType == _currentTenantService.CurrentEnvType
                        )
                    ))
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return when skill does not exist or is outside the caller's tenant.
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                return serviceResponse;
            }

            // IMPORTANT NOTE: tenant opt-outs hide the library skill from pickers; the detail
            // IMPORTANT NOTE: view reports it as inactive instead of hiding it entirely so an
            // IMPORTANT NOTE: admin can still curate and re-enable it without mutating the tracked entity.
            var isTenantDisabledForGet = false;
            if (skill.Type == ComponentTypeEnum.Platform)
            {
                isTenantDisabledForGet = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForGet && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();
            }

            if ((isTenantDisabledForGet || LibrarySkillVisibility.IsSwitchedOff(skill)) &&
                !LibrarySkillVisibility.IsLibraryAdmin(_userManagementGuardService))
            {
                serviceResponse.Message = "Skill not found";
                return serviceResponse;
            }

            // Platform default skills are read-only and viewable by visible tenants, so they
            // skip the per-user share check.
            var accessLevel = ResourceAccessTypeEnum.View;
            if (skill.Type != ComponentTypeEnum.Platform)
            {
                var (canView, resolvedAccessLevel) = await _resourceUserAccessService.GetResourceAccessAsync(
                    _userId,
                    skill.Id,
                    ResourceTypeEnum.Skill,
                    skill.CreatedByUserId,
                    skill.IsTenantWideAccess,
                    new[]
                    {
                        ResourceAccessTypeEnum.Owner,
                        ResourceAccessTypeEnum.Edit,
                        ResourceAccessTypeEnum.View,
                    }
                );

                // Return forbidden when user lacks view permission.
                if (!canView)
                {
                    _logger.LogWarning("User {UserId} attempted to access skill {SkillId} without permission.", _userId, skill.Id);
                    serviceResponse.Message = "You do not have permission to view this skill";
                    return serviceResponse;
                }

                accessLevel = resolvedAccessLevel ?? ResourceAccessTypeEnum.View;
            }

            // Map to DTO and set effective access level (Personal for own records).
            var skillDto = skill.Adapt<SkillDto>();
            // IMPORTANT NOTE: overlay the tenant opt-out on the DTO so the tracked entity stays unmodified.
            if (skill.Type == ComponentTypeEnum.Platform && isTenantDisabledForGet)
            {
                skillDto.IsActive = false;
            }
            skillDto.IsTenantDisabled = isTenantDisabledForGet;
            skillDto.AccessLevel = skill.CreatedByUserId == _userId
                ? ResourceAccessTypeEnum.Personal
                : accessLevel;

            // Attach the file count without loading file content.
            skillDto.FileCount = (await GetFileCountsAsync(new[] { skill.Id })).GetValueOrDefault(skill.Id, 0);

            serviceResponse.Update("Skill retrieved successfully", 200, skillDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving skill {SkillId} for user {UserId}", skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Retrieves a skill by its name within the current environment and tenant.
    /// </summary>
    public async Task<ServiceResponse<SkillDto>> GetSkillByNameAsync(string skillName)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<SkillDto>.Create("Failed to retrieve skill. Please try again", 404);

        try
        {
            // Validate the provided skill name.
            if (string.IsNullOrWhiteSpace(skillName))
            {
                serviceResponse.Message = "A valid skill name is required";
                return serviceResponse;
            }

            // Normalize input for case-insensitive comparison.
            var normalizedName = skillName.Trim().ToLowerInvariant();

            // Retrieve the skill by name within the current tenant.
            // IMPORTANT NOTE: platform rows are tenant-scoped by convention, so a
            // tenant (TA) library row is visible only to its own tenant while a
            // global (SA) row is visible to every tenant.
            var currentTenantIdForName = _currentTenantService.CurrentTenantId;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Name.ToLower() == normalizedName &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == currentTenantIdForName)
                        ) ||
                        (
                            w.Type != ComponentTypeEnum.Platform &&
                            w.TenantId == currentTenantIdForName &&
                            w.EnvType == _currentTenantService.CurrentEnvType
                        )
                    ))
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .OrderBy(i => i.Type == ComponentTypeEnum.Platform ? 0 : 1)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return when skill does not exist or is outside the caller's tenant.
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                return serviceResponse;
            }

            // IMPORTANT NOTE: tenant opt-outs hide the library skill from pickers; the detail
            // IMPORTANT NOTE: view reports it as inactive instead of hiding it entirely so an
            // IMPORTANT NOTE: admin can still curate and re-enable it without mutating the tracked entity.
            var isTenantDisabledForName = false;
            if (skill.Type == ComponentTypeEnum.Platform)
            {
                isTenantDisabledForName = await _unitOfWork.TenantSkillRepo
                    .GetByConditionAsync(w => w.TenantId == currentTenantIdForName && w.SkillId == skill.Id)
                    .IgnoreQueryFilters()
                    .AnyAsync();
            }

            // Platform default skills are read-only and viewable by visible tenants, so they
            // skip the per-user share check.
            var accessLevel = ResourceAccessTypeEnum.View;
            if (skill.Type != ComponentTypeEnum.Platform)
            {
                var (canView, resolvedAccessLevel) = await _resourceUserAccessService.GetResourceAccessAsync(
                    _userId,
                    skill.Id,
                    ResourceTypeEnum.Skill,
                    skill.CreatedByUserId,
                    skill.IsTenantWideAccess,
                    new[]
                    {
                        ResourceAccessTypeEnum.Owner,
                        ResourceAccessTypeEnum.Edit,
                        ResourceAccessTypeEnum.View,
                    }
                );

                // Return forbidden when user lacks view permission.
                if (!canView)
                {
                    _logger.LogWarning("User {UserId} attempted to access skill {SkillName} without permission.", _userId, skillName);
                    serviceResponse.Message = "You do not have permission to view this skill";
                    return serviceResponse;
                }

                accessLevel = resolvedAccessLevel ?? ResourceAccessTypeEnum.View;
            }

            // Map to DTO and set effective access level (Personal for own records).
            var skillDto = skill.Adapt<SkillDto>();
            // IMPORTANT NOTE: overlay the tenant opt-out on the DTO so the tracked entity stays unmodified.
            if (skill.Type == ComponentTypeEnum.Platform && isTenantDisabledForName)
            {
                skillDto.IsActive = false;
            }
            skillDto.IsTenantDisabled = isTenantDisabledForName;
            skillDto.AccessLevel = skill.CreatedByUserId == _userId
                ? ResourceAccessTypeEnum.Personal
                : accessLevel;

            // Attach the file count without loading file content.
            skillDto.FileCount = (await GetFileCountsAsync(new[] { skill.Id })).GetValueOrDefault(skill.Id, 0);

            serviceResponse.Update("Skill retrieved successfully", 200, skillDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving skill {SkillName} for user {UserId}", skillName, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Inserts a new skill.
    /// </summary>
    public async Task<ServiceResponse<SkillDto>> InsertSkillAsync(SkillDto skillDto)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<SkillDto>.Create("Failed to create skill. Please try again", 400);

        try
        {
            // Block creating new skills while in the PROD environment.
            var prodBlock = CreateResourceGuard.Validate<SkillDto>(
                _currentTenantService.CurrentEnvType,
                "skill");
            if (prodBlock != null)
            {
                return prodBlock;
            }

            // Normalize DTO string properties before validation and persistence.
            skillDto = TrimDtoStringPropsUtil.TrimDtoStringProps(skillDto);

            // Validate that skill name is provided.
            if (string.IsNullOrWhiteSpace(skillDto.Name))
            {
                serviceResponse.Message = "Skill name is required to create a skill";
                return serviceResponse;
            }

            // Validate that the skill name follows the kebab-case convention.
            if (!SkillNameRegex.IsMatch(skillDto.Name))
            {
                serviceResponse.Message = "Skill name must contain lowercase letters, numbers and single hyphens only (e.g. pdf-report-generator)";
                return serviceResponse;
            }

            // Library skills are created through this endpoint too: a global (SA)
            // skill is visible to every tenant, a tenant skill only to its own.
            var isLibrarySkill = skillDto.Type == ComponentTypeEnum.Platform;
            if (isLibrarySkill)
            {
                if (skillDto.IsGlobal)
                {
                    if (!_userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString()))
                    {
                        serviceResponse.Message = "Only super admins can add global library skills";
                        serviceResponse.StatusCode = 403;
                        return serviceResponse;
                    }
                }
                else if (!(_userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString()) ||
                           _userManagementGuardService.HasRole(CustomRolesEnum.TA.ToString()) ||
                           _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString())))
                {
                    serviceResponse.Message = "Only tenant admins and orchestrator managers can add tenant library skills";
                    serviceResponse.StatusCode = 403;
                    return serviceResponse;
                }
            }

            // Check duplicate name within tenant and current environment to avoid conflicts.
            // Library skills are env-agnostic, so a visible library name blocks the name too.
            var currentTenantIdForInsert = _currentTenantService.CurrentTenantId;
            var existingSkill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Name.ToLower() == skillDto.Name.ToLower() &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == currentTenantIdForInsert)
                        ) ||
                        (
                            w.TenantId == currentTenantIdForInsert &&
                            w.EnvType == _currentTenantService.CurrentEnvType
                        )
                    )
                )
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (existingSkill != null)
            {
                serviceResponse.Message = "A skill with this name already exists";
                return serviceResponse;
            }

            var isGlobalPlatformSkill = isLibrarySkill && skillDto.IsGlobal;
            var (folderError, folderStatusCode) = await ValidateFolderAssignmentAsync(skillDto.FolderId, isGlobalPlatformSkill);
            if (folderError != null)
                return serviceResponse.Update(folderError, folderStatusCode);

            // Map DTO to entity, keeping the requested library type for admins,
            // and set audit fields.
            var newSkill = skillDto.Adapt<Skill>();
            newSkill.FolderId = skillDto.FolderId;
            newSkill.Type = isLibrarySkill ? ComponentTypeEnum.Platform : ComponentTypeEnum.Custom;
            newSkill.IsGlobal = isLibrarySkill && skillDto.IsGlobal;
            newSkill.EnvType = _currentTenantService.CurrentEnvType;
            newSkill.CreatedByUserId = _userId;
            newSkill.LastModifiedByUserId = _userId;
            newSkill.IsResourceAccessRestricted = true;
            // IMPORTANT NOTE: library skills stay outside every space, so a platform row never carries a SpaceId.
            if (newSkill.Type == ComponentTypeEnum.Platform)
            {
                newSkill.SpaceId = null;
                newSkill.IsTenantWideAccess = false;
            }


            // Persist the new skill and its initial version in one transaction.
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.SkillRepo.InsertAsync(newSkill);
                await _unitOfWork.SaveAsync();
                await _versionRecorder.RecordSkillVersionAsync(newSkill, Array.Empty<SkillFile>(), "Created skill");
            });

            // Assign creator as resource owner.
            if (!await _resourceUserAccessService.AssignOwnerAsync(_userId, newSkill.Id, ResourceTypeEnum.Skill))
            {
                _logger.LogWarning("Failed assigning owner access for skill {SkillId}", newSkill.Id);
                return serviceResponse;
            }

            // Map persisted entity to DTO.
            var resultDto = newSkill.Adapt<SkillDto>();

            // Load creator username for the response.
            var createdByUser = await _unitOfWork.WorkspaceUserRepo
                .GetByConditionAsync(u => u.Id == _userId)
                .FirstOrDefaultAsync();
            resultDto.CreatedBy = createdByUser?.UserName;

            // Set ownership access level (Personal: created by the caller).
            resultDto.AccessLevel = ResourceAccessTypeEnum.Personal;

            serviceResponse.Update("Skill created successfully", 201, resultDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error inserting skill for user {UserId}", _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Imports a skill with files from a public GitHub location.
    /// </summary>
    public async Task<ServiceResponse<SkillDto>> ImportSkillFromGitHubAsync(ImportSkillFromGitHubDto importDto, CancellationToken cancellationToken = default)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<SkillDto>.Create("Failed to import skill from GitHub. Please try again", 400);

        try
        {
            var prodBlock = CreateResourceGuard.Validate<SkillDto>(
                _currentTenantService.CurrentEnvType,
                "skill");
            if (prodBlock != null)
            {
                return prodBlock;
            }

            importDto = TrimDtoStringPropsUtil.TrimDtoStringProps(importDto);

            if (string.IsNullOrWhiteSpace(importDto.Name))
            {
                serviceResponse.Message = "Skill name is required to import a skill";
                return serviceResponse;
            }

            if (!SkillNameRegex.IsMatch(importDto.Name))
            {
                serviceResponse.Message = "Skill name must contain lowercase letters, numbers and single hyphens only (e.g. pdf-report-generator)";
                return serviceResponse;
            }

            if (string.IsNullOrWhiteSpace(importDto.GitHubUrl))
            {
                serviceResponse.Message = "GitHub URL is required to import a skill";
                return serviceResponse;
            }

            // IMPORTANT NOTE: GitHub import creates library rows too: a global (SA)
            // skill is visible to every tenant, a tenant skill only to its own.
            var isLibrarySkill = importDto.Type == ComponentTypeEnum.Platform;
            if (isLibrarySkill)
            {
                if (importDto.IsGlobal)
                {
                    if (!_userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString()))
                    {
                        serviceResponse.Message = "Only super admins can add global library skills";
                        serviceResponse.StatusCode = 403;
                        return serviceResponse;
                    }
                }
                else if (!(_userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString()) ||
                           _userManagementGuardService.HasRole(CustomRolesEnum.TA.ToString()) ||
                           _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString())))
                {
                    serviceResponse.Message = "Only tenant admins and orchestrator managers can add tenant library skills";
                    serviceResponse.StatusCode = 403;
                    return serviceResponse;
                }
            }

            var currentTenantIdForImport = _currentTenantService.CurrentTenantId;
            var existingSkill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Name.ToLower() == importDto.Name.ToLower() &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == currentTenantIdForImport)
                        ) ||
                        (
                            w.TenantId == currentTenantIdForImport &&
                            w.EnvType == _currentTenantService.CurrentEnvType
                        )
                    )
                )
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (existingSkill != null)
            {
                serviceResponse.Message = "A skill with this name already exists";
                return serviceResponse;
            }

            var isGlobalPlatformSkill = isLibrarySkill && importDto.IsGlobal;
            var (folderError, folderStatusCode) = await ValidateFolderAssignmentAsync(importDto.FolderId, isGlobalPlatformSkill);
            if (folderError != null)
                return serviceResponse.Update(folderError, folderStatusCode);

            if (!SkillRegistryHelpers.TryParseGitHubUrl(importDto.GitHubUrl, out var location, out var parseError) || location is null)
            {
                serviceResponse.Message = parseError;
                return serviceResponse;
            }

            var fetch = await FetchGitHubSkillFilesAsync(importDto.GitHubUrl.Trim(), location, cancellationToken);
            if (!fetch.Succeeded)
            {
                serviceResponse.Message = fetch.Error;
                return serviceResponse;
            }

            if (!fetch.Files.TryGetValue("SKILL.md", out var skillMd) || string.IsNullOrWhiteSpace(skillMd))
            {
                serviceResponse.Message = "SKILL.md was not found at this GitHub location";
                return serviceResponse;
            }

            if (!SkillMarkdownParser.HasNameOrDescription(skillMd))
            {
                serviceResponse.Message = "SKILL.md is missing valid front-matter and cannot be imported";
                return serviceResponse;
            }

            var parsed = SkillMarkdownParser.Parse(skillMd, importDto.Name);
            if (parsed is null)
            {
                serviceResponse.Message = "SKILL.md is missing valid front-matter and cannot be imported";
                return serviceResponse;
            }

            var newSkill = new Skill
            {
                Id = Guid.NewGuid(),
                TenantId = _currentTenantService.CurrentTenantId,
                SpaceId = null,
                Name = importDto.Name,
                Description = string.IsNullOrWhiteSpace(importDto.Description) ? parsed.Value.Description : importDto.Description,
                FolderId = importDto.FolderId,
                Type = isLibrarySkill ? ComponentTypeEnum.Platform : ComponentTypeEnum.Custom,
                EnvType = _currentTenantService.CurrentEnvType,
                CreatedByUserId = _userId,
                LastModifiedByUserId = _userId,
                IsResourceAccessRestricted = true,
                IsTenantWideAccess = false,
                IsGlobal = isLibrarySkill && importDto.IsGlobal,
                IsActive = true,
            };
            // IMPORTANT NOTE: library skills stay outside every space, so a platform row never carries a SpaceId.
            if (newSkill.Type == ComponentTypeEnum.Platform)
            {
                newSkill.SpaceId = null;
            }

            var importedFiles = new List<SkillFile>();
            var now = DateTimeOffset.UtcNow;
            foreach (var (filePath, content) in fetch.Files)
            {
                importedFiles.Add(new SkillFile
                {
                    Id = Guid.NewGuid(),
                    TenantId = _currentTenantService.CurrentTenantId,
                    SkillId = newSkill.Id,
                    FileName = filePath,
                    Content = content,
                    FileType = InferImportedFileType(filePath),
                    IsRunnable = filePath.EndsWith(".py", StringComparison.OrdinalIgnoreCase),
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId,
                    CreatedOn = now,
                    LastModifiedOn = now,
                    IsDisabled = false,
                });
            }

            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.SkillRepo.InsertAsync(newSkill);
                await _unitOfWork.SkillFileRepo.InsertAsync(importedFiles);
                await _unitOfWork.SaveAsync();
                await _versionRecorder.RecordSkillVersionAsync(newSkill, importedFiles, "Imported from GitHub");
            });

            if (!await _resourceUserAccessService.AssignOwnerAsync(_userId, newSkill.Id, ResourceTypeEnum.Skill))
            {
                _logger.LogWarning("Failed assigning owner access for imported skill {SkillId}", newSkill.Id);
                var createdFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(f => f.SkillId == newSkill.Id)
                    .ToListAsync();
                foreach (var createdFile in createdFiles)
                {
                    _unitOfWork.SkillFileRepo.Delete(createdFile);
                }
                _unitOfWork.SkillRepo.Delete(newSkill);
                await _unitOfWork.SaveAsync();
                return serviceResponse;
            }

            var resultDto = newSkill.Adapt<SkillDto>();
            var createdByUser = await _unitOfWork.WorkspaceUserRepo
                .GetByConditionAsync(u => u.Id == _userId)
                .FirstOrDefaultAsync();
            resultDto.CreatedBy = createdByUser?.UserName;
            resultDto.AccessLevel = ResourceAccessTypeEnum.Personal;
            resultDto.FileCount = fetch.Files.Count;

            serviceResponse.Update("Skill imported successfully", 201, resultDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error importing skill from GitHub for user {UserId}", _userId);
        }

        return serviceResponse;
    }

    public async Task<ServiceResponse<SkillGitHubPreviewDto>> PreviewSkillFromGitHubAsync(PreviewSkillFromGitHubDto previewDto, CancellationToken cancellationToken = default)
    {
        var serviceResponse = ServiceResponse<SkillGitHubPreviewDto>.Create("Failed to preview skill from GitHub. Please try again", 400);

        try
        {
            previewDto = TrimDtoStringPropsUtil.TrimDtoStringProps(previewDto);

            if (string.IsNullOrWhiteSpace(previewDto.GitHubUrl))
            {
                serviceResponse.Message = "GitHub URL is required to preview a skill";
                return serviceResponse;
            }

            if (!SkillRegistryHelpers.TryParseGitHubUrl(previewDto.GitHubUrl, out var location, out var parseError) || location is null)
            {
                serviceResponse.Message = parseError;
                return serviceResponse;
            }

            var fetch = await FetchGitHubSkillFilesAsync(previewDto.GitHubUrl.Trim(), location, cancellationToken);
            if (!fetch.Succeeded)
            {
                serviceResponse.Message = fetch.Error;
                return serviceResponse;
            }

            if (!fetch.Files.TryGetValue("SKILL.md", out var skillMd) || string.IsNullOrWhiteSpace(skillMd))
            {
                serviceResponse.Message = "SKILL.md was not found at this GitHub location";
                return serviceResponse;
            }

            if (!SkillMarkdownParser.HasNameOrDescription(skillMd))
            {
                serviceResponse.Message = "SKILL.md is missing valid front-matter and cannot be imported";
                return serviceResponse;
            }

            var fallback = SuggestSkillName(location);
            var parsed = SkillMarkdownParser.Parse(skillMd, fallback);
            if (parsed is null)
            {
                serviceResponse.Message = "SKILL.md is missing valid front-matter and cannot be imported";
                return serviceResponse;
            }

            var suggestedName = SanitizeSuggestedSkillName(parsed.Value.Name, fallback);
            serviceResponse.Update(
                $"Found {fetch.Files.Count} file(s) in this skill",
                200,
                new SkillGitHubPreviewDto
                {
                    Name = suggestedName,
                    Description = parsed.Value.Description?.Trim() ?? string.Empty,
                    FileCount = fetch.Files.Count,
                });
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error previewing skill from GitHub for user {UserId}", _userId);
        }

        return serviceResponse;
    }

    private static string SuggestSkillName(SkillRegistryHelpers.GitHubSkillLocation location)
    {
        var candidate = location.SubPath.Split('/').LastOrDefault(s => !string.IsNullOrWhiteSpace(s) && !s.Equals("SKILL.md", StringComparison.OrdinalIgnoreCase))
            ?? location.Repo;
        var sanitized = SanitizeSuggestedSkillName(candidate, "imported-skill");
        return string.IsNullOrWhiteSpace(sanitized) ? "imported-skill" : sanitized;
    }

    private static string SanitizeSuggestedSkillName(string? raw, string fallback)
    {
        var lowered = (raw ?? string.Empty).Trim().ToLowerInvariant();
        var builder = new System.Text.StringBuilder(lowered.Length);
        foreach (var ch in lowered)
        {
            builder.Append(ch is >= 'a' and <= 'z' or >= '0' and <= '9' ? ch : '-');
        }
        var collapsed = Regex.Replace(builder.ToString(), "-{2,}", "-").Trim('-');
        if (collapsed.Length > 255)
            collapsed = collapsed[..255].Trim('-');
        if (string.IsNullOrWhiteSpace(collapsed) || !char.IsLetter(collapsed[0]))
            collapsed = string.IsNullOrWhiteSpace(collapsed) ? fallback : $"skill-{collapsed}".Trim('-');
        if (!SkillNameRegex.IsMatch(collapsed))
            return fallback;
        return collapsed;
    }

    /// <summary>
    /// Updates an existing skill.
    /// </summary>
    public async Task<ServiceResponse<SkillDto>> UpdateSkillAsync(SkillDto skillDto)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<SkillDto>.Create("Failed to update skill. Please try again", 400);

        try
        {
            // Normalize DTO string properties before validation and persistence.
            skillDto = TrimDtoStringPropsUtil.TrimDtoStringProps(skillDto);

            // Validate that skill ID is provided.
            if (skillDto.Id == Guid.Empty)
            {
                serviceResponse.Message = "A valid skill ID is required to update a skill";
                return serviceResponse;
            }

            // Validate that skill name is provided.
            if (string.IsNullOrWhiteSpace(skillDto.Name))
            {
                serviceResponse.Message = "Skill name is required to update a skill";
                return serviceResponse;
            }

            // Retrieve the existing skill for update.
            // IMPORTANT NOTE: platform rows are env-agnostic by convention, so they match on visibility alone.
            var currentTenantIdForUpdate = _currentTenantService.CurrentTenantId;
            var currentEnvForUpdate = _currentTenantService.CurrentEnvType;
            var existingSkill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Id == skillDto.Id &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == currentTenantIdForUpdate)
                        ) ||
                        (
                            w.Type != ComponentTypeEnum.Platform &&
                            w.TenantId == currentTenantIdForUpdate &&
                            w.EnvType == currentEnvForUpdate
                        )
                    ))
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return when skill is missing.
            if (existingSkill == null)
            {
                serviceResponse.Message = "Skill not found";
                return serviceResponse;
            }

            // Require OM for PROD edits based on the persisted skill environment.
            var prodUpdateBlock = ProdResourceUpdateGuard.Validate<SkillDto>(
                existingSkill.EnvType,
                _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()),
                "skill");
            if (prodUpdateBlock != null)
            {
                return prodUpdateBlock;
            }

            // Verify user has edit or owner permission.
            // IMPORTANT NOTE: tenant-wide access grants View only, and GetResourceAccessAsync returns
            // success for it whatever levels are asked, so it is not passed here.
            var (canEdit, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _userId,
                existingSkill.Id,
                ResourceTypeEnum.Skill,
                existingSkill.CreatedByUserId,
                false,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                    ResourceAccessTypeEnum.Edit,
                }
            );

            // Return forbidden when user lacks update permission.
            if (!canEdit || LacksLibraryWriteRole(existingSkill))
            {
                _logger.LogWarning("User {UserId} attempted unauthorized skill update {SkillId}", _userId, existingSkill.Id);
                serviceResponse.Message = "You do not have access to update this skill";
                return serviceResponse;
            }

            // Reject any attempt to rename an existing skill; names are immutable after creation.
            if (!string.Equals(existingSkill.Name, skillDto.Name, StringComparison.Ordinal))
            {
                serviceResponse.Message = "Skill name cannot be changed after creation";
                return serviceResponse;
            }

            if (existingSkill.Description != skillDto.Description)
            {
                existingSkill.Description = skillDto.Description;
            }

            if (existingSkill.Type != ComponentTypeEnum.Platform &&
                existingSkill.IsTenantWideAccess != skillDto.IsTenantWideAccess)
            {
                existingSkill.IsTenantWideAccess = skillDto.IsTenantWideAccess;
            }

            if (existingSkill.IsActive != skillDto.IsActive)
            {
                existingSkill.IsActive = skillDto.IsActive;
            }

            if (skillDto.IsDisabled.HasValue && existingSkill.IsDisabled != skillDto.IsDisabled.Value)
            {
                existingSkill.IsDisabled = skillDto.IsDisabled.Value;
            }

            // Update audit metadata.
            existingSkill.LastModifiedByUserId = _userId;
            existingSkill.LastModifiedOn = DateTimeOffset.UtcNow;

            // Persist changes and record the matching version in one transaction.
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync($"skill-version:{existingSkill.Id}");
                var existingFiles = await _unitOfWork.SkillFileRepo
                    .GetByConditionAsync(file => file.SkillId == existingSkill.Id)
                    .IgnoreQueryFilters()
                    .ToListAsync();
                _unitOfWork.SkillRepo.Update(existingSkill);
                await _unitOfWork.SaveAsync();
                await _versionRecorder.RecordSkillVersionAsync(existingSkill, existingFiles, "Edited skill details");
            });

            // Map updated entity to DTO.
            var resultDto = existingSkill.Adapt<SkillDto>();

            // Load last modifier username for the response.
            var lastModifiedUser = await _unitOfWork.WorkspaceUserRepo
                .GetByConditionAsync(u => u.Id == existingSkill.LastModifiedByUserId)
                .FirstOrDefaultAsync();
            resultDto.LastModifiedBy = lastModifiedUser?.UserName;

            // Determine access level based on ownership.
            resultDto.AccessLevel = existingSkill.CreatedByUserId == _userId
                ? ResourceAccessTypeEnum.Personal
                : ResourceAccessTypeEnum.Edit;

            serviceResponse.Update("Skill updated successfully", 200, resultDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error updating skill for user {UserId}", _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Moves a skill into a folder or to the unfiled list.
    /// </summary>
    public async Task<ServiceResponse<bool>> MoveSkillToFolderAsync(MoveSkillToFolderDto moveSkillToFolderDto)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to move skill", 500);

        try
        {
            if (moveSkillToFolderDto.SkillId == Guid.Empty)
                return serviceResponse.Update("A valid skill ID is required", 400);

            var currentTenantId = _currentTenantService.CurrentTenantId;
            var currentSpaceId = _currentTenantService.CurrentSpaceId;
            var currentEnv = _currentTenantService.CurrentEnvType;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Id == moveSkillToFolderDto.SkillId &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == currentTenantId)
                        ) ||
                        (
                            w.Type != ComponentTypeEnum.Platform &&
                            w.TenantId == currentTenantId &&
                            w.EnvType == currentEnv &&
                            (currentSpaceId == Guid.Empty ? w.SpaceId == null : w.SpaceId == currentSpaceId)
                        )
                    ))
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (skill == null)
                return serviceResponse.Update("Skill not found", 404);

            var prodUpdateBlock = ProdResourceUpdateGuard.Validate<bool>(
                skill.EnvType,
                _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString()),
                "skill");
            if (prodUpdateBlock != null)
                return prodUpdateBlock;

            if (skill.Type == ComponentTypeEnum.Platform)
            {
                if (LacksLibraryWriteRole(skill))
                    return serviceResponse.Update("You do not have access to move this skill", 403);
            }
            else
            {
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

                if (!canEdit)
                    return serviceResponse.Update("You do not have access to move this skill", 403);
            }

            var isGlobalPlatformSkill = skill.Type == ComponentTypeEnum.Platform && skill.IsGlobal;
            var (folderError, folderStatusCode) = await ValidateFolderAssignmentAsync(moveSkillToFolderDto.FolderId, isGlobalPlatformSkill);
            if (folderError != null)
                return serviceResponse.Update(folderError, folderStatusCode);

            skill.FolderId = moveSkillToFolderDto.FolderId;
            skill.LastModifiedByUserId = _userId;
            skill.LastModifiedOn = DateTimeOffset.UtcNow;

            _unitOfWork.SkillRepo.Update(skill);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse;

            return serviceResponse.Update("Skill moved", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error moving skill {SkillId} for user {UserId}", moveSkillToFolderDto.SkillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Deletes a skill by its ID.
    /// </summary>
    public async Task<ServiceResponse<bool>> DeleteSkillAsync(Guid skillId)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete skill. Please try again", 400, false);

        try
        {
            // Validate the provided skill ID.
            if (skillId == Guid.Empty)
            {
                serviceResponse.Message = "A valid skill ID is required to delete a skill";
                return serviceResponse;
            }

            // Retrieve the skill for deletion.
            // IMPORTANT NOTE: platform rows are env-agnostic by convention, so they match on visibility alone.
            var currentTenantIdForDelete = _currentTenantService.CurrentTenantId;
            var currentEnvForDelete = _currentTenantService.CurrentEnvType;
            var skill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Id == skillId &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == currentTenantIdForDelete)
                        ) ||
                        (
                            w.Type != ComponentTypeEnum.Platform &&
                            w.TenantId == currentTenantIdForDelete &&
                            w.EnvType == currentEnvForDelete
                        )
                    ))
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            // Return 404 when skill does not exist.
            if (skill == null)
            {
                serviceResponse.Message = "Skill not found";
                return serviceResponse;
            }

            // PROD-guard: block deletion of PROD skills or skills with a same-name PROD twin.
            var guardBlock = await DeleteResourceGuard.ValidateAsync(
                _unitOfWork.SkillRepo,
                skill.EnvType,
                skill.Name,
                w => w.Name.ToLower() == skill.Name.ToLower() &&
                     w.EnvType == ConfigureEnvironmentType.Prod &&
                     w.TenantId == skill.TenantId &&
                     w.SpaceId == skill.SpaceId,
                "skill");
            if (guardBlock != null)
            {
                return guardBlock;
            }

            // Verify owner permission for deletion.
            var (canDelete, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                _userId,
                skill.Id,
                ResourceTypeEnum.Skill,
                skill.CreatedByUserId,
                false,
                new[]
                {
                    ResourceAccessTypeEnum.Owner,
                }
            );

            // Return forbidden when user lacks delete permission.
            if (!canDelete || LacksLibraryWriteRole(skill))
            {
                _logger.LogWarning("User {UserId} attempted unauthorized skill deletion {SkillId}", _userId, skill.Id);
                serviceResponse.Message = "You do not have access to delete this skill";
                return serviceResponse;
            }

            // Remove resource shares before deleting the skill.
            await _resourceUserAccessService.DeleteResourceUserAccessesAsync(skill.Id, ResourceTypeEnum.Skill);
            await _resourceFlowAccessService.DeleteResourceFlowAccessesAsync(ResourceTypeEnum.Skill, skill.Id);

            // Delete skill and save changes.
            _unitOfWork.SkillRepo.Delete(skill);
            await _unitOfWork.SaveAsync();

            serviceResponse.Update("Skill deleted successfully", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error deleting skill {SkillId} for user {UserId}", skillId, _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Deletes multiple skills by their IDs.
    /// </summary>
    public async Task<ServiceResponse<bool>> DeleteSkillsAsync(List<Guid> skillIds)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete skills. Please try again", 400, false);

        try
        {
            // Validate the input list.
            if (skillIds == null || skillIds.Count == 0)
            {
                serviceResponse.Message = "No skills specified for deletion";
                return serviceResponse;
            }

            // Filter out empty GUIDs and remove duplicates.
            var requestedIds = skillIds
                .Where(id => id != Guid.Empty)
                .Distinct()
                .ToList();

            // Return error if no valid IDs remain.
            if (requestedIds.Count == 0)
            {
                serviceResponse.Message = "No valid skill IDs were provided";
                return serviceResponse;
            }

            // Load all requested skills from the database.
            // IMPORTANT NOTE: platform rows are env-agnostic by convention, so they match on visibility alone.
            var currentTenantIdForBulkDelete = _currentTenantService.CurrentTenantId;
            var currentEnvForBulkDelete = _currentTenantService.CurrentEnvType;
            var allMatchedSkills = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    requestedIds.Contains(w.Id) &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == currentTenantIdForBulkDelete)
                        ) ||
                        (
                            w.Type != ComponentTypeEnum.Platform &&
                            w.TenantId == currentTenantIdForBulkDelete &&
                            w.EnvType == currentEnvForBulkDelete
                        )
                    ))
                .IgnoreQueryFilters()
                .ToListAsync();

            // Ensure every requested ID matches an existing skill.
            if (allMatchedSkills.Count != requestedIds.Count)
            {
                serviceResponse.Message = "One or more skills were not found";
                return serviceResponse;
            }

            // Validate owner access + PROD-guard for every skill before deletion.
            var blockedNames = new List<string>();
            foreach (var skill in allMatchedSkills)
            {
                var (canDelete, _) = await _resourceUserAccessService.GetResourceAccessAsync(
                    _userId,
                    skill.Id,
                    ResourceTypeEnum.Skill,
                    skill.CreatedByUserId,
                    false,
                    new[]
                    {
                        ResourceAccessTypeEnum.Owner,
                    }
                );

                // Return forbidden if any skill cannot be deleted by the user.
                if (!canDelete || LacksLibraryWriteRole(skill))
                {
                    _logger.LogWarning("User {UserId} attempted unauthorized bulk skill deletion", _userId);
                    serviceResponse.Message = "You do not have access to delete one or more skills";
                    return serviceResponse;
                }

                // PROD-guard: block the whole batch if any skill is PROD or has a same-name PROD twin.
                var guardBlock = await DeleteResourceGuard.ValidateAsync(
                    _unitOfWork.SkillRepo,
                    skill.EnvType,
                    skill.Name,
                    w => w.Name.ToLower() == skill.Name.ToLower() &&
                         w.EnvType == ConfigureEnvironmentType.Prod &&
                         w.TenantId == skill.TenantId &&
                         w.SpaceId == skill.SpaceId,
                    "skill");
                if (guardBlock != null)
                {
                    blockedNames.Add(skill.Name);
                }
            }

            // Reject the entire batch when any selected skill is protected by the PROD guard.
            if (blockedNames.Count > 0)
            {
                serviceResponse.Message =
                    $"Cannot delete the following skill(s) because they are published (PROD) or have a same-name PROD version: {string.Join(", ", blockedNames)}";
                return serviceResponse;
            }

            // Remove all associated resource shares for the skills.
            await _resourceUserAccessService.DeleteResourceUserAccessesAsync(requestedIds, ResourceTypeEnum.Skill);
            await _resourceFlowAccessService.DeleteResourceFlowAccessesAsync(ResourceTypeEnum.Skill, requestedIds);

            // Delete each skill from the repository.
            foreach (var skill in allMatchedSkills)
            {
                _unitOfWork.SkillRepo.Delete(skill);
            }

            // Persist deletions.
            await _unitOfWork.SaveAsync();

            serviceResponse.Update($"{allMatchedSkills.Count} skill(s) deleted successfully", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error deleting multiple skills for user {UserId}", _userId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Retrieves all skills accessible to the current user for desktop sync.
    /// </summary>
    public async Task<ServiceResponse<IEnumerable<SkillSyncDto>>> GetSkillsForSyncAsync()
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<IEnumerable<SkillSyncDto>>.Create("Failed to retrieve skills for sync. Please try again", 400);

        try
        {
            // Validate input identifiers.
            if (_currentTenantService.CurrentTenantId == Guid.Empty)
            {
                serviceResponse.Message = "A valid tenant ID is required";
                return serviceResponse;
            }

            if (_currentTenantService.CurrentUserId == Guid.Empty)
            {
                serviceResponse.Message = "A valid user ID is required";
                return serviceResponse;
            }

            // Shares granted to the target user, folded into the skill query as an EXISTS
            // subquery so personal + shared skills are read in a single database round trip.
            var sharedShares = _unitOfWork.ResourceUserAccessRepo.GetByConditionAsync(rs =>
                rs.TenantId == _currentTenantService.CurrentTenantId &&
                rs.UserId == _currentTenantService.CurrentUserId &&
                rs.ResourceType == ResourceTypeEnum.Skill &&
                (
                    rs.AccessLevel == ResourceAccessTypeEnum.Owner ||
                    rs.AccessLevel == ResourceAccessTypeEnum.View ||
                    rs.AccessLevel == ResourceAccessTypeEnum.Edit
                ));

            // Load skills within the tenant that are global, tenant-wide, explicitly shared, or owned by the user.
            var skills = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.TenantId == _currentTenantService.CurrentTenantId &&
                    w.EnvType == _currentTenantService.CurrentEnvType &&
                    (
                        w.CreatedByUserId == _currentTenantService.CurrentUserId ||
                        w.IsTenantWideAccess ||
                        sharedShares.Any(rs => rs.ResourceId == w.Id)
                    )
                )
                .OrderByDescending(o => o.CreatedOn)
                .Include(i => i.Files)
                .ThenInclude(i2 => i2.CreatedByUser)
                .ToListAsync();

            // Project entities to sync DTOs preserving full file content.
            var syncDtoList = skills.Select(skill => new SkillSyncDto
            {
                Name = skill.Name,
                Description = skill.Description,
                Files = skill.Files?.Select(file => new SkillFileDto
                {
                    Id = file.Id,
                    SkillId = file.SkillId,
                    FileName = file.FileName,
                    Content = file.Content,
                    FileType = file.FileType,
                    IsRunnable = file.IsRunnable,
                    RunnablePackages = file.RunnablePackages,
                    RunnableTimeoutSeconds = file.RunnableTimeoutSeconds,
                    CreatedBy = file.CreatedByUser != null
                        ? file.CreatedByUser.FirstName + " " + file.CreatedByUser.LastName
                        : null,
                    CreatedOn = file.CreatedOn,
                }).ToList() ?? new List<SkillFileDto>(),
            }).ToList();

            serviceResponse.Update("Skills retrieved for sync successfully", 200, syncDtoList);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving skills for sync for tenant {TenantId} and user {UserId}", _currentTenantService.CurrentTenantId, _currentTenantService.CurrentUserId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Retrieves all platform default skills available to the current tenant.
    /// </summary>
    public async Task<ServiceResponse<IEnumerable<SkillDto>>> GetPlatformSkillsAsync(bool includeDisabled = false)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<IEnumerable<SkillDto>>.Create("Failed to retrieve platform skills. Please try again", 400);

        try
        {
            // IMPORTANT NOTE: library rows are tenant-scoped by convention, not by the
            // query filter: global (SA) rows are visible to every tenant while tenant
            // (TA) rows are visible only to their own tenant.
            var currentTenantId = _currentTenantService.CurrentTenantId;

            // Load platform-managed skills visible to the current tenant.
            var platformSkills = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Type == ComponentTypeEnum.Platform &&
                    (w.IsGlobal || w.TenantId == currentTenantId))
                .OrderByDescending(o => o.CreatedOn)
                .Include(i => i.CreatedByUser)
                .Include(i => i.LastModifiedByUser)
                .IgnoreQueryFilters()
                .ToListAsync();

            // Tenant opt-outs: a row here means the tenant disabled that library skill.
            var disabledSkillIds = await _unitOfWork.TenantSkillRepo
                .GetByConditionAsync(w => w.TenantId == currentTenantId)
                .IgnoreQueryFilters()
                .Select(w => w.SkillId)
                .ToListAsync();
            var disabledSkillIdSet = disabledSkillIds.ToHashSet();

            var curatesLibrary = includeDisabled && LibrarySkillVisibility.IsLibraryAdmin(_userManagementGuardService);
            if (!curatesLibrary)
            {
                platformSkills = platformSkills
                    .Where(s => !LibrarySkillVisibility.IsSwitchedOff(s) && !disabledSkillIdSet.Contains(s.Id))
                    .ToList();
            }
            else if (!_userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString()))
            {
                platformSkills = platformSkills
                    .Where(s => s.IsActive || !s.IsGlobal)
                    .ToList();
            }

            // IMPORTANT NOTE: the scoped library pages gate edit/delete on this
            // field, so rows the caller added read Personal and the rest View.
            var ownerSkillIds = platformSkills
                .Where(s => s.CreatedByUserId == _userId)
                .Select(s => s.Id)
                .ToHashSet();
            var skillDtoList = platformSkills.Adapt<List<SkillDto>>();
            skillDtoList.ForEach(fe => fe.AccessLevel = ownerSkillIds.Contains(fe.Id)
                ? ResourceAccessTypeEnum.Personal
                : ResourceAccessTypeEnum.View);

            // IMPORTANT NOTE: IsActive doubles as the tenant-visible enabled state
            // for library rows (mirroring library tools), so the table toggle and
            // pickers read one field: globally off or tenant-disabled reads inactive.
            skillDtoList.ForEach(fe => fe.IsActive = fe.IsActive && !disabledSkillIdSet.Contains(fe.Id));
            skillDtoList.ForEach(fe => fe.IsTenantDisabled = disabledSkillIdSet.Contains(fe.Id));

            var platformFileCounts = await GetFileCountsAsync(platformSkills.Select(s => s.Id));
            skillDtoList.ForEach(dto => dto.FileCount = platformFileCounts.GetValueOrDefault(dto.Id, 0));

            serviceResponse.Update("Platform skills retrieved successfully", 200, skillDtoList);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving platform skills for tenant {TenantId}", _currentTenantService.CurrentTenantId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Retrieves skills accessible to the current user in selectable option format.
    /// Includes personal, shared, and platform default skills that are active and not disabled.
    /// </summary>
    public async Task<ServiceResponse<IEnumerable<SelectOption>>> GetSelectableSkillOptionsAsync(Guid? flowId = null)
    {
        var serviceResponse = new ServiceResponse<IEnumerable<SelectOption>>
        {
            Data = null,
            StatusCode = 400,
            Message = "Failed to retrieve skill options. Please try again"
        };

        try
        {
            // Shares granted to the current user, folded into the skill query as an EXISTS
            // subquery so personal + shared skills are read in a single database round trip.
            // IMPORTANT NOTE: platform rows live under the platform tenant and carry no
            // environment, so the tenant/space query filter is bypassed and custom rows
            // (and these shares) are scoped explicitly.
            var currentTenantId = _currentTenantService.CurrentTenantId;
            var currentSpaceId = _currentTenantService.CurrentSpaceId;
            var sharedShares = _unitOfWork.ResourceUserAccessRepo.GetByConditionAsync(rs =>
                rs.TenantId == currentTenantId &&
                rs.UserId == _userId &&
                rs.ResourceType == ResourceTypeEnum.Skill &&
                (
                    rs.AccessLevel == ResourceAccessTypeEnum.Owner ||
                    rs.AccessLevel == ResourceAccessTypeEnum.View ||
                    rs.AccessLevel == ResourceAccessTypeEnum.Edit
                ));

            // Tenant opt-outs of library skills, folded into the skill query as an
            // EXISTS subquery so the toggle is read in a single database round trip.
            var disabledSkills = _unitOfWork.TenantSkillRepo.GetByConditionAsync(ts =>
                ts.TenantId == currentTenantId);

            var limitToAgent = flowId.HasValue;
            var assignedSkillIds = await _resourceFlowAccessService.GetAssignedResourceIdsForFlowAsync(ResourceTypeEnum.Skill, flowId);

            var options = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.IsDisabled == false &&
                    w.IsActive &&
                    (!limitToAgent || !w.IsResourceAccessRestricted || assignedSkillIds.Contains(w.Id)) &&
                    (
                        (
                            w.Type == ComponentTypeEnum.Platform &&
                            (w.IsGlobal || w.TenantId == currentTenantId) &&
                            !disabledSkills.Any(ts => ts.SkillId == w.Id)
                        ) ||
                        (
                            w.Type != ComponentTypeEnum.Platform &&
                            w.TenantId == currentTenantId &&
                            (currentSpaceId == Guid.Empty ? w.SpaceId == null : w.SpaceId == currentSpaceId) &&
                            w.EnvType == _currentTenantService.CurrentEnvType &&
                            (
                                w.CreatedByUserId == _userId ||
                                w.IsTenantWideAccess ||
                                sharedShares.Any(rs => rs.ResourceId == w.Id)
                            )
                        )
                    )
                )
                .OrderBy(s => s.Name)
                .ThenBy(s => s.Type == ComponentTypeEnum.Platform ? 1 : 0)
                .Select(s => new SelectOption
                {
                    Value = s.Name,
                    Label = s.Name,
                    Description = s.Description,
                })
                .IgnoreQueryFilters()
                .ToListAsync();
            var distinctOptions = options
                .DistinctBy(o => o.Value, StringComparer.Ordinal)
                .OrderBy(o => o.Value, StringComparer.Ordinal)
                .ToList();

            serviceResponse.Data = distinctOptions;
            serviceResponse.StatusCode = 200;
            serviceResponse.Message = "Skill options retrieved successfully";
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving skill options for user {UserId}", _userId);
        }

        return serviceResponse;
    }

    private bool LacksLibraryWriteRole(Skill skill)
    {
        if (skill.Type != ComponentTypeEnum.Platform)
        {
            return false;
        }

        return skill.IsGlobal
            ? !_userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString())
            : !LibrarySkillVisibility.IsLibraryAdmin(_userManagementGuardService);
    }

    private async Task<(string? Error, int StatusCode)> ValidateFolderAssignmentAsync(Guid? folderId, bool isGlobalPlatformSkill)
    {
        if (!folderId.HasValue)
            return (null, 200);

        var folder = await _unitOfWork.SkillFolderRepo
            .GetByConditionAsync(f => f.Id == folderId.Value)
            .FirstOrDefaultAsync();

        if (folder == null)
            return ("Folder not found", 404);

        if (isGlobalPlatformSkill && !folder.IsGlobal)
            return ("Platform skills can only be placed in platform folders", 400);

        return (null, 200);
    }

    /// <summary>
    /// Enables or disables a library skill for the current tenant.
    /// </summary>
    public async Task<ServiceResponse<SkillDto>> SetSkillEnabledStateAsync(Guid skillId, bool isEnabled)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<SkillDto>.Create(
            $"Failed to {(isEnabled ? "enable" : "disable")} library skill.",
            500);

        try
        {
            var currentTenantId = _currentTenantService.CurrentTenantId;

            // Library skills are visible by convention: global rows to every tenant,
            // tenant rows only to their own tenant.
            var platformSkill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Id == skillId &&
                    w.Type == ComponentTypeEnum.Platform &&
                    (w.IsGlobal || w.TenantId == currentTenantId))
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (platformSkill == null || currentTenantId == Guid.Empty)
            {
                return serviceResponse.Update("Skill not found.", 404);
            }

            if (platformSkill.IsDisabled)
            {
                return serviceResponse.Update("Library skill is disabled.", 400);
            }

            var existingOptOut = await _unitOfWork.TenantSkillRepo
                .GetByConditionAsync(w => w.TenantId == currentTenantId && w.SkillId == skillId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (isEnabled && existingOptOut != null)
            {
                _unitOfWork.TenantSkillRepo.Delete(existingOptOut);

                if (!await _unitOfWork.SaveAsync())
                {
                    _logger.LogError("Failed to enable library skill {SkillId} for tenant {TenantId}.", skillId, currentTenantId);
                    return serviceResponse;
                }
            }
            else if (!isEnabled && existingOptOut == null)
            {
                // IMPORTANT NOTE: concurrent disables race on the unique (TenantId, SkillId) index, so a duplicate insert reads as success.
                try
                {
                    await _unitOfWork.TenantSkillRepo.InsertAsync(new TenantSkill
                    {
                        Id = Guid.NewGuid(),
                        TenantId = currentTenantId,
                        SkillId = skillId,
                        CreatedByUserId = _userId,
                        CreatedOn = DateTimeOffset.UtcNow,
                    });

                    if (!await _unitOfWork.SaveAsync())
                    {
                        _logger.LogError("Failed to disable library skill {SkillId} for tenant {TenantId}.", skillId, currentTenantId);
                        return serviceResponse;
                    }
                }
                catch (DbUpdateException ex) when (IsTenantSkillUniqueViolation(ex))
                {
                    // IMPORTANT NOTE: another request won the race; the tenant opt-out already exists so the disable still holds.
                }
            }

            var resultDto = platformSkill.Adapt<SkillDto>();
            resultDto.AccessLevel = ResourceAccessTypeEnum.View;
            resultDto.IsActive = platformSkill.IsActive && isEnabled;
            resultDto.IsTenantDisabled = !isEnabled;

            return serviceResponse.Update(
                $"Library skill {(isEnabled ? "enabled" : "disabled")} successfully.",
                200,
                resultDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to set enabled state for library skill {SkillId}.", skillId);
        }

        return serviceResponse;
    }

    /// <summary>
    /// Enables or disables a global library skill for the platform.
    /// </summary>
    public async Task<ServiceResponse<SkillDto>> SetSkillGlobalStateAsync(Guid skillId, bool isEnabled)
    {
        // Initialize a failed response in case the operation does not complete successfully.
        var serviceResponse = ServiceResponse<SkillDto>.Create(
            $"Failed to {(isEnabled ? "enable" : "disable")} global library skill.",
            500);

        try
        {
            // IMPORTANT NOTE: global rows are platform-owned, so any super admin
            // may flip platform-wide availability; per-tenant availability stays
            // on the tenant opt-out toggle.
            var globalSkill = await _unitOfWork.SkillRepo
                .GetByConditionAsync(w =>
                    w.Id == skillId &&
                    w.Type == ComponentTypeEnum.Platform &&
                    w.IsGlobal)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (globalSkill == null)
            {
                return serviceResponse.Update("Skill not found.", 404);
            }

            // IMPORTANT NOTE: a platform-disabled library skill stays off until re-enabled at the source.
            if (globalSkill.IsDisabled)
            {
                return serviceResponse.Update("Library skill is disabled.", 400);
            }

            globalSkill.IsActive = isEnabled;
            globalSkill.LastModifiedByUserId = _userId;
            globalSkill.LastModifiedOn = DateTimeOffset.UtcNow;
            _unitOfWork.SkillRepo.Update(globalSkill);

            if (!await _unitOfWork.SaveAsync())
            {
                _logger.LogError("Failed to set global state for library skill {SkillId}.", skillId);
                return serviceResponse;
            }

            var resultDto = globalSkill.Adapt<SkillDto>();
            resultDto.AccessLevel = ResourceAccessTypeEnum.View;
            // IMPORTANT NOTE: IsActive doubles as the tenant-visible enabled state, so overlay the caller's opt-out here too.
            var currentTenantIdForGlobal = _currentTenantService.CurrentTenantId;
            var isTenantDisabledForGlobal = await _unitOfWork.TenantSkillRepo
                .GetByConditionAsync(w => w.TenantId == currentTenantIdForGlobal && w.SkillId == globalSkill.Id)
                .IgnoreQueryFilters()
                .AnyAsync();
            resultDto.IsActive = globalSkill.IsActive && !isTenantDisabledForGlobal;
            resultDto.IsTenantDisabled = isTenantDisabledForGlobal;

            return serviceResponse.Update(
                $"Global library skill {(isEnabled ? "enabled" : "disabled")} successfully.",
                200,
                resultDto);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Failed to set global state for library skill {SkillId}.", skillId);
        }

        return serviceResponse;
    }

    private static bool IsTenantSkillUniqueViolation(DbUpdateException ex)
    {
        // IMPORTANT NOTE: Npgsql surfaces the unique (TenantId, SkillId) clash as SQLSTATE 23505 on the inner exception.
        var message = ex.InnerException?.Message ?? ex.Message;
        return message.Contains("23505", StringComparison.OrdinalIgnoreCase)
            || message.Contains("duplicate key", StringComparison.OrdinalIgnoreCase)
            || message.Contains("unique", StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>
    /// Counts files per skill without materialising file content.
    /// </summary>
    private async Task<Dictionary<Guid, int>> GetFileCountsAsync(IEnumerable<Guid> skillIds)
    {
        // Avoid a query for an empty set.
        var ids = skillIds.Distinct().ToList();
        if (ids.Count == 0)
        {
            return new Dictionary<Guid, int>();
        }

        // Single grouped count; never selects the Content column.
        return await _unitOfWork.SkillFileRepo
            .GetByConditionAsync(f => ids.Contains(f.SkillId))
            .GroupBy(f => f.SkillId)
            .Select(g => new { SkillId = g.Key, Count = g.Count() })
            .ToDictionaryAsync(x => x.SkillId, x => x.Count);
    }

    private sealed record GitHubFetchResult(bool Succeeded, Dictionary<string, string> Files, string Error)
    {
        public static GitHubFetchResult Fail(string error)
        {
            return new(false, new(StringComparer.OrdinalIgnoreCase), error);
        }
    }

    private async Task<GitHubFetchResult> FetchGitHubSkillFilesAsync(
        string url,
        SkillRegistryHelpers.GitHubSkillLocation location,
        CancellationToken cancellationToken)
    {
        using var httpClient = _httpClientFactory.CreateClient();
        httpClient.Timeout = TimeSpan.FromSeconds(15);
        httpClient.DefaultRequestHeaders.UserAgent.ParseAdd("avintra-skill-import");

        if (location.IsRaw || location.IsSingleFile)
        {
            string rawUrl = location.IsRaw ? url : SkillRegistryHelpers.BuildRawUrl(location, location.Branch ?? "main");
            var fileName = location.SubPath.Split('/').LastOrDefault() ?? string.Empty;
            if (!fileName.Equals("SKILL.md", StringComparison.Ordinal))
            {
                return GitHubFetchResult.Fail("URL must point to a SKILL.md file");
            }

            string content;
            try
            {
                using var response = await httpClient.GetAsync(rawUrl, cancellationToken);
                if (response.StatusCode == System.Net.HttpStatusCode.NotFound)
                {
                    return GitHubFetchResult.Fail("GitHub location was not found or is private. Only public locations can be imported.");
                }
                if (!response.IsSuccessStatusCode)
                {
                    return GitHubFetchResult.Fail("Could not fetch SKILL.md from this GitHub URL. Check the URL and try again.");
                }
                var bytes = await response.Content.ReadAsByteArrayAsync(cancellationToken);
                if (bytes.Length == 0 || bytes.Length > 1024 * 1024)
                {
                    return GitHubFetchResult.Fail("SKILL.md from this GitHub URL is empty or too large (max 1 MB)");
                }
                content = System.Text.Encoding.UTF8.GetString(bytes);
            }
            catch (OperationCanceledException)
            {
                return GitHubFetchResult.Fail("Fetching SKILL.md from GitHub timed out. Try again.");
            }
            catch
            {
                return GitHubFetchResult.Fail("Could not fetch SKILL.md from this GitHub URL. Check the URL and try again.");
            }

            if (string.IsNullOrWhiteSpace(content))
            {
                return GitHubFetchResult.Fail("SKILL.md from this GitHub URL is empty");
            }

            return new(true, new(StringComparer.OrdinalIgnoreCase) { ["SKILL.md"] = content }, string.Empty);
        }

        var branches = location.Branch is not null ? new[] { location.Branch } : new[] { "main", "master" };
        var notFound = false;
        var skillNotFound = false;
        foreach (var branch in branches)
        {
            byte[] zipball;
            try
            {
                using var response = await httpClient.GetAsync(SkillRegistryHelpers.BuildZipballUrl(location, branch), cancellationToken);
                if (response.StatusCode == System.Net.HttpStatusCode.NotFound)
                {
                    notFound = true;
                    continue;
                }
                if (!response.IsSuccessStatusCode)
                {
                    continue;
                }
                var length = response.Content.Headers.ContentLength;
                if (length is > 10 * 1024 * 1024)
                {
                    return GitHubFetchResult.Fail("GitHub repository archive is too large (max 10 MB)");
                }
                zipball = await response.Content.ReadAsByteArrayAsync(cancellationToken);
                if (zipball.Length == 0 || zipball.Length > 10 * 1024 * 1024)
                {
                    return GitHubFetchResult.Fail("GitHub repository archive is empty or too large (max 10 MB)");
                }
            }
            catch (OperationCanceledException)
            {
                return GitHubFetchResult.Fail("Fetching the GitHub repository timed out. Try again.");
            }
            catch
            {
                continue;
            }

            SkillRegistryHelpers.SkillArchiveResult extracted;
            try
            {
                extracted = await SkillRegistryHelpers.TryExtractSkillDirectoryAsync(zipball, location.SubPath, cancellationToken);
            }
            catch (OperationCanceledException)
            {
                return GitHubFetchResult.Fail("Fetching the GitHub repository timed out. Try again.");
            }
            catch
            {
                return GitHubFetchResult.Fail("Could not read the GitHub repository archive. Try again.");
            }

            if (extracted.Failure == SkillRegistryHelpers.SkillArchiveFailure.TooLarge)
            {
                return GitHubFetchResult.Fail("Imported skill files are too large (max 1 MB per file, 5 MB total)");
            }
            if (extracted.Failure == SkillRegistryHelpers.SkillArchiveFailure.TooManyFiles)
            {
                return GitHubFetchResult.Fail($"The skill folder contains too many files (max {SkillRegistryHelpers.MaxSkillFiles})");
            }
            if (extracted.Failure == SkillRegistryHelpers.SkillArchiveFailure.UnsafePath)
            {
                return GitHubFetchResult.Fail("The skill folder contains a file path that is not supported for import");
            }
            if (extracted.Failure == SkillRegistryHelpers.SkillArchiveFailure.DuplicatePath)
            {
                return GitHubFetchResult.Fail("The skill folder contains file paths that differ only by case");
            }
            if (extracted.Failure != SkillRegistryHelpers.SkillArchiveFailure.None)
            {
                if (extracted.Failure == SkillRegistryHelpers.SkillArchiveFailure.NotFound)
                {
                    skillNotFound = true;
                    continue;
                }
                return GitHubFetchResult.Fail("Could not read the GitHub repository archive. Try again.");
            }

            return new(true, extracted.Files, string.Empty);
        }

        if (skillNotFound)
        {
            return GitHubFetchResult.Fail("SKILL.md was not found at this GitHub location");
        }
        if (notFound)
        {
            return GitHubFetchResult.Fail("GitHub location was not found or is private. Only public locations can be imported.");
        }
        return GitHubFetchResult.Fail("Could not fetch this GitHub location. Check the URL and try again.");
    }

    private static string? InferImportedFileType(string fileName)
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
