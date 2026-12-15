using System.Linq.Expressions;

namespace WorkspaceAPIs.Features.Tools.Helpers;

/// <summary>
/// The access rules shared by the connector catalog and the per-turn Home chat re-check.
/// </summary>
public static class ConnectorAccessHelpers
{
    /// <summary>
    /// Builds the custom-tool usability predicate for one user, space and environment.
    /// </summary>
    public static Expression<Func<Tool, bool>> BuildUsableCustomToolsPredicate(
        Guid tenantId,
        Guid userId,
        ConfigureEnvironmentType envType,
        Guid? spaceId,
        IReadOnlyDictionary<Guid, ResourceAccessTypeEnum> resourceAccessMap) =>
        w =>
            w.IsActive &&
            !w.IsDisabled &&
            w.Type == ComponentTypeEnum.Custom &&
            w.TenantId == tenantId &&
            w.EnvType == envType &&
            w.SpaceId == spaceId &&
            (w.IsTenantWideAccess ||
             w.CreatedByUserId == userId ||
             resourceAccessMap.Keys.Contains(w.Id));
}
