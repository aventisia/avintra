namespace WorkspaceAPIs.Helpers;

public sealed class QueueAccessInfo
{
    public bool IsOwner { get; init; }
    public bool CanEdit { get; init; }
    public bool CanRead { get; init; }
    public bool CanProcess { get; init; }
    public bool CanAdd { get; init; }
    public bool CanDeleteItem { get; init; }
    public bool HasRunAccess { get; init; }
    public ResourceAccessTypeEnum EffectiveAccessLevel { get; init; } = ResourceAccessTypeEnum.View;
}

public static class QueueAccessHelpers
{
    public static bool IsApiKeyRequest(HttpContext? httpContext)
        => httpContext?.Items.ContainsKey(ApiKeyAuthorizeAttribute.ApiKeyContextItem) == true;

    public static Task<QueueRunClaim?> GetRunClaimAsync(
        HttpContext? httpContext,
        EnvironmentConfig environmentConfig,
        IUnitOfWork unitOfWork,
        Guid currentTenantId)
        => QueueRunClaimHelper.ValidateAsync(httpContext, environmentConfig, unitOfWork, currentTenantId);

    public static async Task<QueueAccessInfo> GetAccessAsync(
        Queue queue,
        Guid userId,
        IUnitOfWork unitOfWork,
        QueueRunClaim? runClaim,
        Guid currentSpaceId)
    {
        var isCreator = userId != Guid.Empty && queue.CreatedByUserId == userId;

        var shareLevels = userId == Guid.Empty
            ? new List<ResourceAccessTypeEnum>()
            : await unitOfWork.ResourceUserAccessRepo
                .GetByConditionAsync(w =>
                    w.UserId == userId &&
                    w.ResourceId == queue.Id &&
                    w.ResourceType == ResourceTypeEnum.Queue &&
                    (w.TenantId == queue.TenantId || w.TenantId == Guid.Empty))
                .IgnoreQueryFilters()
                .Select(w => w.AccessLevel)
                .ToListAsync();

        var isOwnerShare = shareLevels.Any(level =>
            level == ResourceAccessTypeEnum.Owner || level == ResourceAccessTypeEnum.Personal);
        var isEditShare = shareLevels.Any(level =>
            level == ResourceAccessTypeEnum.Edit || level == ResourceAccessTypeEnum.FullAccess);
        var isViewShare = shareLevels.Contains(ResourceAccessTypeEnum.View);
        var isCreateShare = shareLevels.Contains(ResourceAccessTypeEnum.Create);
        var isDeleteShare = shareLevels.Contains(ResourceAccessTypeEnum.Delete);

        var isLegacyMember = userId != Guid.Empty && await unitOfWork.QueueUserRepo
            .GetByConditionAsync(w =>
                w.QueueId == queue.Id &&
                w.UserId == userId &&
                w.TenantId == queue.TenantId)
            .IgnoreQueryFilters()
            .AnyAsync();

        var isTenantWideInSpace = queue.IsTenantWideAccess && IsInRequestSpace(queue, currentSpaceId);

        var hasRunAccess = false;
        if (runClaim != null &&
            runClaim.TenantId == queue.TenantId &&
            runClaim.EnvType == queue.EnvType)
        {
            if (!queue.IsResourceAccessRestricted)
            {
                hasRunAccess = true;
            }
            else
            {
                hasRunAccess = await unitOfWork.ResourceFlowAccessRepo
                    .GetByConditionAsync(w =>
                        w.TenantId == queue.TenantId &&
                        w.ResourceType == ResourceTypeEnum.Queue &&
                        w.ResourceId == queue.Id &&
                        runClaim.FlowIds.Contains(w.FlowId))
                    .AnyAsync();
            }
        }

        var isOwner = isCreator || isOwnerShare;
        var canEdit = isOwner || isEditShare;
        var canRead = canEdit || isViewShare || isCreateShare || isDeleteShare || isTenantWideInSpace || isLegacyMember || hasRunAccess;
        var canAdd = isOwner || isEditShare || isCreateShare || hasRunAccess;
        var canDeleteItem = isOwner || isEditShare || isDeleteShare || hasRunAccess;

        var canProcess = queue.Type == QueueTypesEnum.Agent
            ? isOwner || isEditShare || hasRunAccess
            : isOwner || isEditShare || isViewShare || isTenantWideInSpace || isLegacyMember || hasRunAccess;

        var effectiveAccessLevel = isOwner
            ? ResourceAccessTypeEnum.Owner
            : isEditShare || hasRunAccess
                ? ResourceAccessTypeEnum.Edit
                : ResourceAccessTypeEnum.View;

        return new QueueAccessInfo
        {
            IsOwner = isOwner,
            CanEdit = canEdit,
            CanRead = canRead,
            CanProcess = canProcess,
            CanAdd = canAdd,
            CanDeleteItem = canDeleteItem,
            HasRunAccess = hasRunAccess,
            EffectiveAccessLevel = effectiveAccessLevel
        };
    }

    public static async Task<QueueAccessInfo> GetAccessAsync(
        Queue queue,
        Guid userId,
        IUnitOfWork unitOfWork,
        Guid currentTenantId,
        Guid currentSpaceId,
        HttpContext? httpContext,
        EnvironmentConfig environmentConfig)
    {
        var runClaim = await GetRunClaimAsync(httpContext, environmentConfig, unitOfWork, currentTenantId);
        return await GetAccessAsync(queue, userId, unitOfWork, runClaim, currentSpaceId);
    }

    public static bool IsInRequestSpace(Queue queue, Guid currentSpaceId)
        => (queue.SpaceId ?? Guid.Empty) == currentSpaceId;

    public static IQueryable<Queue> InRequestSpace(IQueryable<Queue> query, Guid currentSpaceId)
        => query.Where(q => (q.SpaceId ?? Guid.Empty) == currentSpaceId);

    public static Task<Queue?> ResolveQueueByIdAsync(
        IUnitOfWork unitOfWork,
        Guid queueId,
        Guid tenantId,
        ConfigureEnvironmentType envType)
        => unitOfWork.QueueRepo
            .GetByConditionAsync(q =>
                q.Id == queueId &&
                q.TenantId == tenantId &&
                q.EnvType == envType)
            .IgnoreQueryFilters()
            .FirstOrDefaultAsync();

    public static Task<Queue?> ResolveQueueByNameAsync(
        IUnitOfWork unitOfWork,
        string queueName,
        Guid tenantId,
        ConfigureEnvironmentType envType,
        Guid? currentSpaceId = null)
    {
        var query = unitOfWork.QueueRepo
            .GetByConditionAsync(q =>
                q.TenantId == tenantId &&
                q.Name.ToLower() == queueName.ToLower() &&
                q.EnvType == envType)
            .IgnoreQueryFilters();

        if (currentSpaceId.HasValue)
        {
            query = InRequestSpace(query, currentSpaceId.Value);
        }

        return query
            .OrderBy(q => q.CreatedOn)
            .ThenBy(q => q.Id)
            .FirstOrDefaultAsync();
    }
}
