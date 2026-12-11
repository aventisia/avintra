namespace WorkspaceAPIs.Services;

/// <summary>
/// Reports live publish phases to the user who started the publish.
/// </summary>
public interface IPublishProgressService
{
    /// <summary>
    /// Sends one publish phase event to the publishing user.
    /// </summary>
    /// <param name="userId">The ID of the user who started the publish.</param>
    /// <param name="flowVersionId">The flow version being published.</param>
    /// <param name="phase">The phase key, for example collect, dev-access, clone, prod-access, or finalize.</param>
    /// <param name="group">The resource group, when the phase runs per group.</param>
    /// <param name="state">The phase state: running, passed, or failed.</param>
    /// <param name="message">An optional failure message.</param>
    /// <param name="groups">The resource groups that apply to the flow, on the plan event only.</param>
    Task ReportAsync(Guid userId, Guid flowVersionId, string phase, string? group, string state, string? message = null, IReadOnlyList<string>? groups = null);
}
