namespace WorkspaceAPIs.Services;

public class SkillFoldersTableService : ISkillFoldersTableService
{
    private const string GlobalFolderNameUniqueIndex = "IX_ai_SkillFolders_Global_Name";
    private const string TenantFolderNameUniqueIndex = "IX_ai_SkillFolders_TenantId_Name";

    private readonly ILogger<SkillFoldersTableService> _logger;
    private readonly IUnitOfWork _unitOfWork;
    private readonly IUserManagementGuardService _userManagementGuardService;
    private readonly Guid _userId;

    public SkillFoldersTableService(
        ILogger<SkillFoldersTableService> logger,
        IUnitOfWork unitOfWork,
        IUserManagementGuardService userManagementGuardService,
        IHttpContextAccessor httpContextAccessor)
    {
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());

        _logger = logger;
        _unitOfWork = unitOfWork;
        _userManagementGuardService = userManagementGuardService;
    }

    public async Task<ServiceResponse<IEnumerable<SkillFolderDto>>> GetSkillFoldersAsync()
    {
        var serviceResponse = ServiceResponse<IEnumerable<SkillFolderDto>>.Create("Failed to fetch folders", 500);

        try
        {
            var folders = await _unitOfWork.SkillFolderRepo
                .GetByConditionAsync(w => true)
                .OrderBy(o => o.Name)
                .ToListAsync();

            var folderDtos = folders.Adapt<List<SkillFolderDto>>();
            var managedFolderIds = folderDtos
                .Where(folderDto => CanManageFolder(folderDto.IsGlobal))
                .Select(folderDto => folderDto.Id)
                .ToList();

            if (managedFolderIds.Count > 0)
            {
                var skillCounts = await GetSkillCountsByFolderAsync(managedFolderIds);
                folderDtos.ForEach(folderDto => folderDto.SkillCount = CanManageFolder(folderDto.IsGlobal)
                    ? skillCounts.GetValueOrDefault(folderDto.Id)
                    : 0);
            }

            return serviceResponse.Update(null, 200, folderDtos);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error retrieving skill folders.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<SkillFolderDto>> InsertSkillFolderAsync(InsertSkillFolderDto insertSkillFolderDto)
    {
        var serviceResponse = ServiceResponse<SkillFolderDto>.Create("Failed to add folder", 500);

        try
        {
            insertSkillFolderDto = TrimDtoStringPropsUtil.TrimDtoStringProps(insertSkillFolderDto);

            if (string.IsNullOrEmpty(insertSkillFolderDto.Name))
                return serviceResponse.Update("Folder name is required", 400);

            var newFolder = insertSkillFolderDto.Adapt<SkillFolder>();
            newFolder.Id = Guid.NewGuid();
            newFolder.IsGlobal = false;
            newFolder.Description = NullIfEmpty(insertSkillFolderDto.Description);
            newFolder.Color = NullIfEmpty(insertSkillFolderDto.Color);
            newFolder.CreatedByUserId = _userId;
            newFolder.LastModifiedByUserId = _userId;

            var nameTaken = false;
            var saved = false;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync(FolderNameLockKey(insertSkillFolderDto.Name));

                if (await FolderNameExistsAsync(insertSkillFolderDto.Name, null))
                {
                    nameTaken = true;
                    return;
                }

                await _unitOfWork.SkillFolderRepo.InsertAsync(newFolder);
                saved = await _unitOfWork.SaveAsync();
            });

            if (nameTaken)
                return serviceResponse.Update($"A folder named '{insertSkillFolderDto.Name}' already exists.", 409);

            if (!saved)
                return serviceResponse;

            return serviceResponse.Update("Folder added", 201, await GetFolderRowAsync(newFolder.Id));
        }
        catch (DbUpdateException ex) when (IsFolderNameConflict(ex))
        {
            return serviceResponse.Update($"A folder named '{insertSkillFolderDto.Name}' already exists.", 409);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error adding skill folder.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<SkillFolderDto>> InsertPlatformSkillFolderAsync(InsertSkillFolderDto insertSkillFolderDto)
    {
        var serviceResponse = ServiceResponse<SkillFolderDto>.Create("Failed to add folder", 500);

        try
        {
            insertSkillFolderDto = TrimDtoStringPropsUtil.TrimDtoStringProps(insertSkillFolderDto);

            if (string.IsNullOrEmpty(insertSkillFolderDto.Name))
                return serviceResponse.Update("Folder name is required", 400);

            var newFolder = insertSkillFolderDto.Adapt<SkillFolder>();
            newFolder.Id = Guid.NewGuid();
            newFolder.IsGlobal = true;
            newFolder.Description = NullIfEmpty(insertSkillFolderDto.Description);
            newFolder.Color = NullIfEmpty(insertSkillFolderDto.Color);
            newFolder.CreatedByUserId = _userId;
            newFolder.LastModifiedByUserId = _userId;

            var nameTaken = false;
            var saved = false;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync(FolderNameLockKey(insertSkillFolderDto.Name));

                if (await PlatformFolderNameExistsAsync(insertSkillFolderDto.Name, null))
                {
                    nameTaken = true;
                    return;
                }

                await _unitOfWork.SkillFolderRepo.InsertAsync(newFolder);
                saved = await _unitOfWork.SaveAsync();
                if (!saved || !await MergeTenantFoldersIntoAsync(newFolder.Id, newFolder.Name))
                    return;

                saved = await _unitOfWork.SaveAsync();
            });

            if (nameTaken)
                return serviceResponse.Update($"A folder named '{insertSkillFolderDto.Name}' already exists.", 409);

            if (!saved)
                return serviceResponse;

            return serviceResponse.Update("Folder added", 201, await GetFolderRowAsync(newFolder.Id));
        }
        catch (DbUpdateException ex) when (IsFolderNameConflict(ex))
        {
            return serviceResponse.Update($"A folder named '{insertSkillFolderDto.Name}' already exists.", 409);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error adding platform skill folder.");
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<SkillFolderDto>> UpdateSkillFolderAsync(UpdateSkillFolderDto updateSkillFolderDto)
    {
        var serviceResponse = ServiceResponse<SkillFolderDto>.Create("Failed to update folder", 500);

        try
        {
            var folder = await _unitOfWork.SkillFolderRepo
                .GetByConditionAsync(w => w.Id == updateSkillFolderDto.Id)
                .FirstOrDefaultAsync();

            if (folder == null)
                return serviceResponse.Update("Folder not found", 404);

            if (folder.IsGlobal)
                return serviceResponse.Update("Platform folders cannot be changed here", 403);

            updateSkillFolderDto = TrimDtoStringPropsUtil.TrimDtoStringProps(updateSkillFolderDto);

            if (string.IsNullOrEmpty(updateSkillFolderDto.Name))
                return serviceResponse.Update("Folder name is required", 400);

            var nameTaken = false;
            var saved = false;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync(FolderNameLockKey(updateSkillFolderDto.Name));

                if (await FolderNameExistsAsync(updateSkillFolderDto.Name, folder.Id))
                {
                    nameTaken = true;
                    return;
                }

                folder.Name = updateSkillFolderDto.Name;
                folder.Description = NullIfEmpty(updateSkillFolderDto.Description);
                folder.Color = NullIfEmpty(updateSkillFolderDto.Color);
                folder.LastModifiedByUserId = _userId;
                folder.LastModifiedOn = DateTimeOffset.UtcNow;

                _unitOfWork.SkillFolderRepo.Update(folder);
                saved = await _unitOfWork.SaveAsync();
            });

            if (nameTaken)
                return serviceResponse.Update($"A folder named '{updateSkillFolderDto.Name}' already exists.", 409);

            if (!saved)
                return serviceResponse;

            return serviceResponse.Update("Folder updated", 200, await GetFolderRowAsync(folder.Id));
        }
        catch (DbUpdateException ex) when (IsFolderNameConflict(ex))
        {
            return serviceResponse.Update($"A folder named '{updateSkillFolderDto.Name}' already exists.", 409);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error updating skill folder {FolderId}.", updateSkillFolderDto.Id);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<SkillFolderDto>> UpdatePlatformSkillFolderAsync(UpdateSkillFolderDto updateSkillFolderDto)
    {
        var serviceResponse = ServiceResponse<SkillFolderDto>.Create("Failed to update folder", 500);

        try
        {
            var folder = await _unitOfWork.SkillFolderRepo
                .GetByConditionAsync(w => w.Id == updateSkillFolderDto.Id)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (folder == null)
                return serviceResponse.Update("Folder not found", 404);

            if (!folder.IsGlobal)
                return serviceResponse.Update("Only platform folders can be changed here", 403);

            updateSkillFolderDto = TrimDtoStringPropsUtil.TrimDtoStringProps(updateSkillFolderDto);

            if (string.IsNullOrEmpty(updateSkillFolderDto.Name))
                return serviceResponse.Update("Folder name is required", 400);

            var nameTaken = false;
            var saved = false;
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                await _unitOfWork.AcquireAdvisoryLockAsync(FolderNameLockKey(updateSkillFolderDto.Name));

                if (await PlatformFolderNameExistsAsync(updateSkillFolderDto.Name, folder.Id))
                {
                    nameTaken = true;
                    return;
                }

                folder.Name = updateSkillFolderDto.Name;
                folder.Description = NullIfEmpty(updateSkillFolderDto.Description);
                folder.Color = NullIfEmpty(updateSkillFolderDto.Color);
                folder.LastModifiedByUserId = _userId;
                folder.LastModifiedOn = DateTimeOffset.UtcNow;

                _unitOfWork.SkillFolderRepo.Update(folder);
                await MergeTenantFoldersIntoAsync(folder.Id, folder.Name);
                saved = await _unitOfWork.SaveAsync();
            });

            if (nameTaken)
                return serviceResponse.Update($"A folder named '{updateSkillFolderDto.Name}' already exists.", 409);

            if (!saved)
                return serviceResponse;

            return serviceResponse.Update("Folder updated", 200, await GetFolderRowAsync(folder.Id));
        }
        catch (DbUpdateException ex) when (IsFolderNameConflict(ex))
        {
            return serviceResponse.Update($"A folder named '{updateSkillFolderDto.Name}' already exists.", 409);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error updating platform skill folder {FolderId}.", updateSkillFolderDto.Id);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> DeleteSkillFolderAsync(Guid folderId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete folder", 500);

        try
        {
            var folder = await _unitOfWork.SkillFolderRepo
                .GetByConditionAsync(w => w.Id == folderId)
                .FirstOrDefaultAsync();

            if (folder == null)
                return serviceResponse.Update("Folder not found", 404);

            if (folder.IsGlobal)
                return serviceResponse.Update("Platform folders cannot be deleted here", 403);

            // IMPORTANT NOTE: skills in other spaces, environments and users are not tracked by EF here; the ai_Skills.FolderId foreign key (ON DELETE SET NULL) returns them to the unfiled list.
            _unitOfWork.SkillFolderRepo.Delete(folder);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse;

            return serviceResponse.Update("Folder deleted", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error deleting skill folder {FolderId}.", folderId);
            return serviceResponse;
        }
    }

    public async Task<ServiceResponse<bool>> DeletePlatformSkillFolderAsync(Guid folderId)
    {
        var serviceResponse = ServiceResponse<bool>.Create("Failed to delete folder", 500);

        try
        {
            var folder = await _unitOfWork.SkillFolderRepo
                .GetByConditionAsync(w => w.Id == folderId)
                .IgnoreQueryFilters()
                .FirstOrDefaultAsync();

            if (folder == null)
                return serviceResponse.Update("Folder not found", 404);

            if (!folder.IsGlobal)
                return serviceResponse.Update("Only platform folders can be deleted here", 403);

            // IMPORTANT NOTE: skills of every tenant and space are not tracked by EF here; the ai_Skills.FolderId foreign key (ON DELETE SET NULL) returns them to the unfiled list.
            _unitOfWork.SkillFolderRepo.Delete(folder);

            if (!await _unitOfWork.SaveAsync())
                return serviceResponse;

            return serviceResponse.Update("Folder deleted", 200, true);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error deleting platform skill folder {FolderId}.", folderId);
            return serviceResponse;
        }
    }

    private static string FolderNameLockKey(string name)
    {
        return $"skill-folder-name:{name.ToLower()}";
    }

    private static bool IsFolderNameConflict(DbUpdateException exception)
    {
        for (Exception? current = exception; current != null; current = current.InnerException)
        {
            if (current is Npgsql.PostgresException { SqlState: Npgsql.PostgresErrorCodes.UniqueViolation } postgresException &&
                (postgresException.ConstraintName == GlobalFolderNameUniqueIndex ||
                 postgresException.ConstraintName == TenantFolderNameUniqueIndex))
                return true;
        }

        return false;
    }

    private async Task<bool> FolderNameExistsAsync(string name, Guid? excludedFolderId)
    {
        var lowerCaseName = name.ToLower();

        var query = _unitOfWork.SkillFolderRepo
            .GetByConditionAsync(w => w.Name.ToLower() == lowerCaseName);

        if (excludedFolderId.HasValue)
        {
            var excludedId = excludedFolderId.Value;
            query = query.Where(w => w.Id != excludedId);
        }

        return await query.AnyAsync();
    }

    private async Task<bool> PlatformFolderNameExistsAsync(string name, Guid? excludedFolderId)
    {
        var lowerCaseName = name.ToLower();

        var query = _unitOfWork.SkillFolderRepo
            .GetByConditionAsync(w => w.IsGlobal && w.Name.ToLower() == lowerCaseName)
            .IgnoreQueryFilters();

        if (excludedFolderId.HasValue)
        {
            var excludedId = excludedFolderId.Value;
            query = query.Where(w => w.Id != excludedId);
        }

        return await query.AnyAsync();
    }

    private async Task<bool> MergeTenantFoldersIntoAsync(Guid platformFolderId, string name)
    {
        var lowerCaseName = name.ToLower();

        var tenantFolders = await _unitOfWork.SkillFolderRepo
            .GetByConditionAsync(f => !f.IsGlobal && f.Name.ToLower() == lowerCaseName)
            .IgnoreQueryFilters()
            .ToListAsync();

        if (tenantFolders.Count == 0)
            return false;

        var tenantFolderIds = tenantFolders.Select(f => f.Id).ToList();
        var now = DateTimeOffset.UtcNow;
        await _unitOfWork.SkillRepo
            .GetByConditionAsync(s => s.FolderId != null && tenantFolderIds.Contains(s.FolderId.Value))
            .IgnoreQueryFilters()
            .ExecuteUpdateAsync(setters => setters
                .SetProperty(s => s.FolderId, platformFolderId)
                .SetProperty(s => s.LastModifiedByUserId, _userId)
                .SetProperty(s => s.LastModifiedOn, now));

        foreach (var tenantFolder in tenantFolders)
            _unitOfWork.SkillFolderRepo.Delete(tenantFolder);

        return true;
    }

    private static string? NullIfEmpty(string? value)
    {
        return string.IsNullOrEmpty(value) ? null : value;
    }

    private async Task<Dictionary<Guid, int>> GetSkillCountsByFolderAsync(List<Guid> folderIds)
    {
        return await _unitOfWork.SkillRepo
            .GetByConditionAsync(w => w.FolderId != null && folderIds.Contains(w.FolderId.Value))
            .IgnoreQueryFilters()
            .GroupBy(g => g.FolderId!.Value)
            .Select(s => new { FolderId = s.Key, Count = s.Count() })
            .ToDictionaryAsync(k => k.FolderId, v => v.Count);
    }

    private async Task<SkillFolderDto> GetFolderRowAsync(Guid folderId)
    {
        var folder = await _unitOfWork.SkillFolderRepo
            .GetByConditionAsync(w => w.Id == folderId)
            .IgnoreQueryFilters()
            .SingleAsync();

        var folderDto = folder.Adapt<SkillFolderDto>();
        folderDto.SkillCount = CanManageFolder(folder.IsGlobal)
            ? await _unitOfWork.SkillRepo
                .GetByConditionAsync(w => w.FolderId == folderId)
                .IgnoreQueryFilters()
                .CountAsync()
            : 0;

        return folderDto;
    }

    private bool CanManageFolder(bool isGlobal)
    {
        return isGlobal
            ? _userManagementGuardService.HasRole(CustomRolesEnum.SA.ToString())
            : _userManagementGuardService.HasRole(CustomRolesEnum.TA.ToString()) ||
              _userManagementGuardService.HasRole(CustomRolesEnum.OM.ToString());
    }
}
