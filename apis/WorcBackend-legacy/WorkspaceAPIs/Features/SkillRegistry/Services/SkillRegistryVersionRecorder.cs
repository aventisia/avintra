namespace WorkspaceAPIs.Services;

public class SkillRegistryVersionRecorder : ISkillRegistryVersionRecorder
{
    private static readonly Regex SkillNameRegex = new(@"^[a-z][a-z0-9]*(-[a-z0-9]+)*$", RegexOptions.Compiled);

    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly Guid _userId;

    public SkillRegistryVersionRecorder(
        IUnitOfWork unitOfWork,
        IHttpContextAccessor httpContextAccessor,
        ICurrentTenantService currentTenantService)
    {
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _userId = Guid.Parse(httpContextAccessor.HttpContext?.User?.FindFirstValue("uid") ?? Guid.Empty.ToString());
    }

    public async Task<string?> ApplyRootSkillMarkdownMetadataAsync(Skill skill, string markdown)
    {
        var metadata = SkillMarkdownParser.ParseFrontMatter(markdown);
        if (!metadata.HasFrontMatter)
            return null;

        var oldName = skill.Name;
        var oldDescription = skill.Description;
        var nextName = oldName;

        if (metadata.HasName)
        {
            var nameError = await ValidateRequestedNameAsync(skill, metadata.Name!);
            if (nameError != null)
                return nameError;

            var isGlobalLibrary = skill.Type == ComponentTypeEnum.Platform && skill.IsGlobal;
            if (!isGlobalLibrary)
                nextName = metadata.Name!;
        }

        if (metadata.HasDescription)
            skill.Description = metadata.Description;

        if (!string.Equals(nextName, oldName, StringComparison.Ordinal))
            skill.Name = nextName;

        var changed = !string.Equals(skill.Name, oldName, StringComparison.Ordinal) ||
                      !string.Equals(skill.Description, oldDescription, StringComparison.Ordinal);
        if (changed)
        {
            skill.LastModifiedByUserId = _userId;
            skill.LastModifiedOn = DateTimeOffset.UtcNow;
        }

        if (!string.Equals(skill.Name, oldName, StringComparison.Ordinal))
            await RewriteSkillReferencesAsync(skill, oldName, skill.Name);

        return null;
    }

    public Task<string?> ValidateVersionNameAsync(Skill skill, string snapshotName)
    {
        return ValidateRequestedNameAsync(skill, snapshotName);
    }

    public async Task RewriteSkillReferencesAsync(Skill skill, string oldName, string newName)
    {
        if (string.Equals(oldName, newName, StringComparison.Ordinal))
            return;

        var tenantId = skill.TenantId != Guid.Empty ? skill.TenantId : _currentTenantService.CurrentTenantId;
        var currentSpaceId = _currentTenantService.CurrentSpaceId;
        var envType = skill.EnvType;
        var isLibrarySkill = skill.Type == ComponentTypeEnum.Platform;
        var now = DateTimeOffset.UtcNow;

        // IMPORTANT NOTE: custom skill names are only space/env scoped, so their rewrite stays in the
        // current space and the flow versions that resolve to their environment. Tenant library names
        // are tenant-wide and env-agnostic, so their references are rewritten across all spaces.
        var flowVersions = await _unitOfWork.FlowVersionRepo
            .GetByConditionAsync(flowVersion =>
                flowVersion.TenantId == tenantId &&
                (isLibrarySkill ||
                 (currentSpaceId == Guid.Empty ? flowVersion.SpaceId == null : flowVersion.SpaceId == currentSpaceId)) &&
                flowVersion.Flow != null &&
                flowVersion.Flow.TenantId == tenantId &&
                flowVersion.Flow.SpaceId == flowVersion.SpaceId &&
                !flowVersion.IsArchived &&
                (isLibrarySkill ||
                 (envType == ConfigureEnvironmentType.Prod ? flowVersion.IsPublished : !flowVersion.IsPublished)) &&
                ((flowVersion.ReactFlowObject != null && flowVersion.ReactFlowObject.Contains(oldName)) ||
                 (flowVersion.ResourceReferences != null && flowVersion.ResourceReferences.Contains(oldName))))
            .IgnoreQueryFilters()
            .ToListAsync();

        foreach (var flowVersion in flowVersions)
        {
            var changed = false;
            if (flowVersion.ReactFlowObject != null &&
                SkillRegistryHelpers.TryRewriteSkillReferencesInReactFlow(
                    flowVersion.ReactFlowObject,
                    oldName,
                    newName,
                    out var updatedFlow))
            {
                flowVersion.ReactFlowObject = updatedFlow;
                changed = true;
            }

            if (flowVersion.ResourceReferences != null &&
                SkillRegistryHelpers.TryRewriteSkillReferencesInResourceReferences(
                    flowVersion.ResourceReferences,
                    oldName,
                    newName,
                    out var updatedReferences))
            {
                flowVersion.ResourceReferences = updatedReferences;
                changed = true;
            }

            if (changed)
            {
                flowVersion.LastModifiedByUserId = _userId;
                flowVersion.LastModifiedOn = now;
                _unitOfWork.FlowVersionRepo.Update(flowVersion);
            }
        }

        var flowVersionHistories = await _unitOfWork.FlowVersionHistoryRepo
            .GetByConditionAsync(history =>
                history.TenantId == tenantId &&
                history.ReactFlowObject != null &&
                history.ReactFlowObject.Contains(oldName) &&
                history.FlowVersion != null &&
                history.FlowVersion.TenantId == tenantId &&
                (isLibrarySkill ||
                 (currentSpaceId == Guid.Empty ? history.FlowVersion.SpaceId == null : history.FlowVersion.SpaceId == currentSpaceId)) &&
                history.FlowVersion.Flow != null &&
                history.FlowVersion.Flow.TenantId == tenantId &&
                history.FlowVersion.Flow.SpaceId == history.FlowVersion.SpaceId &&
                !history.FlowVersion.IsArchived &&
                (isLibrarySkill ||
                 (envType == ConfigureEnvironmentType.Prod ? history.FlowVersion.IsPublished : !history.FlowVersion.IsPublished)))
            .IgnoreQueryFilters()
            .ToListAsync();

        foreach (var history in flowVersionHistories)
        {
            if (history.ReactFlowObject != null &&
                SkillRegistryHelpers.TryRewriteSkillReferencesInReactFlow(
                    history.ReactFlowObject,
                    oldName,
                    newName,
                    out var updatedFlow))
            {
                history.ReactFlowObject = updatedFlow;
                history.LastModifiedByUserId = _userId;
                history.LastModifiedOn = now;
                _unitOfWork.FlowVersionHistoryRepo.Update(history);
            }
        }
    }

    public async Task RecordSkillVersionAsync(
        Skill skill,
        IReadOnlyCollection<SkillFile> files,
        string changeSummary)
    {
        await _unitOfWork.AcquireAdvisoryLockAsync(SkillVersionLockKey(skill.Id));

        var existingVersions = await _unitOfWork.SkillVersionRepo
            .GetByConditionAsync(version => version.SkillId == skill.Id)
            .IgnoreQueryFilters()
            .OrderByDescending(version => version.VersionNumber)
            .ToListAsync();

        var snapshot = SkillVersionSnapshotHelpers.Create(skill, files);
        var snapshotJson = SkillVersionSnapshotHelpers.Serialize(snapshot);
        var currentVersion = existingVersions.FirstOrDefault(version => version.IsCurrent);
        if (currentVersion != null &&
            string.Equals(currentVersion.SnapshotJson, snapshotJson, StringComparison.Ordinal))
        {
            return;
        }

        if (currentVersion != null)
        {
            currentVersion.IsCurrent = false;
            _unitOfWork.SkillVersionRepo.Update(currentVersion);
            await _unitOfWork.SaveAsync();
        }

        var nextVersionNumber = existingVersions.Count == 0
            ? 1
            : existingVersions.Max(version => version.VersionNumber) + 1;
        var now = DateTimeOffset.UtcNow;
        var version = new SkillVersion
        {
            Id = Guid.NewGuid(),
            TenantId = skill.TenantId != Guid.Empty ? skill.TenantId : _currentTenantService.CurrentTenantId,
            SkillId = skill.Id,
            VersionNumber = nextVersionNumber,
            SnapshotJson = snapshotJson,
            ChangeSummary = changeSummary.Length > 500 ? changeSummary[..500] : changeSummary,
            IsCurrent = true,
            CreatedByUserId = _userId,
            LastModifiedByUserId = _userId,
            CreatedOn = now,
            LastModifiedOn = now,
            IsDisabled = false,
        };

        await _unitOfWork.SkillVersionRepo.InsertAsync(version);

        var keptVersionIds = existingVersions
            .Append(version)
            .OrderByDescending(candidate => candidate.VersionNumber)
            .Take(50)
            .Select(candidate => candidate.Id)
            .ToHashSet();
        keptVersionIds.Add(version.Id);

        var versionsToPrune = existingVersions
            .Where(existing => !keptVersionIds.Contains(existing.Id))
            .ToList();
        if (versionsToPrune.Count > 0)
            _unitOfWork.SkillVersionRepo.Delete(versionsToPrune);

        await _unitOfWork.SaveAsync();
    }

    private async Task<string?> ValidateRequestedNameAsync(Skill skill, string requestedName)
    {
        var normalizedRequestedName = requestedName.Trim();
        if (skill.Type == ComponentTypeEnum.Platform && skill.IsGlobal)
        {
            if (!string.Equals(normalizedRequestedName, skill.Name, StringComparison.Ordinal))
            {
                return $"Global library skill names cannot be changed. Set 'name' in SKILL.md to '{skill.Name}'.";
            }
            return null;
        }

        if (!SkillNameRegex.IsMatch(normalizedRequestedName))
        {
            return "Skill name must contain lowercase letters, numbers and single hyphens only (e.g. pdf-report-generator)";
        }

        if (string.Equals(normalizedRequestedName, skill.Name, StringComparison.Ordinal))
            return null;

        var currentTenantId = _currentTenantService.CurrentTenantId;
        var currentEnvType = _currentTenantService.CurrentEnvType;
        var normalizedLowerName = normalizedRequestedName.ToLowerInvariant();
        var existingSkill = await _unitOfWork.SkillRepo
            .GetByConditionAsync(candidate =>
                candidate.Id != skill.Id &&
                candidate.Name.ToLower() == normalizedLowerName &&
                (
                    (
                        candidate.Type == ComponentTypeEnum.Platform &&
                        (candidate.IsGlobal || candidate.TenantId == currentTenantId)
                    ) ||
                    (
                        candidate.TenantId == currentTenantId &&
                        candidate.EnvType == currentEnvType
                    )
                ))
            .IgnoreQueryFilters()
            .FirstOrDefaultAsync();

        return existingSkill != null ? "A skill with this name already exists" : null;
    }

    private static string SkillVersionLockKey(Guid skillId)
    {
        return $"skill-version:{skillId}";
    }
}
