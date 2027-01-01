using ExecutorLibrary.Helpers;
using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Helpers;

/// <summary>
/// Decides which agent an Avintra Queues tool request may act as.
/// </summary>
public static class QueueToolGrantHelpers
{
    /// <summary>
    /// Returns the agent grant for the caller, or null when the caller may not run any of the actions as that agent.
    /// </summary>
    public static async Task<QueueRunClaim?> ResolveAsync(
        HttpContext httpContext,
        IUnitOfWork unitOfWork,
        IResourceUserAccessService resourceUserAccessService,
        EnvironmentConfig environmentConfig,
        Guid tenantId,
        ConfigureEnvironmentType envType,
        IReadOnlyCollection<string> actions)
    {
        var runClaim = await QueueAccessHelpers.GetRunClaimAsync(httpContext, environmentConfig, unitOfWork, tenantId);
        if (runClaim is not null)
        {
            return runClaim;
        }

        var agentRefId = Guid.TryParse(httpContext.Request.Headers[QueueAccessHelpers.ToolAgentHeaderName], out var headerId)
            ? headerId
            : (Guid?)null;

        if (httpContext.User.Identity?.AuthenticationType == AllowVoiceWorkerAttribute.Scheme)
        {
            var voiceAgent = await AgentToolCallerHelpers.ResolveVoiceAgentAsync(
                httpContext, unitOfWork, resourceUserAccessService, tenantId, agentRefId);
            return voiceAgent is null ? null : CreateGrant(voiceAgent, tenantId, envType);
        }

        if (agentRefId is null ||
            await AgentToolCallerHelpers.ResolveUserAgentAsync(
                httpContext, unitOfWork, resourceUserAccessService, tenantId, agentRefId.Value) is not { } agent)
        {
            return null;
        }

        return agent.CanEdit ||
            ResourceFlowAccessHelpers.GetQueuesToolActions(ReactFlowHelper.Parse(agent.Version.ReactFlowObject)).Overlaps(actions)
                ? CreateGrant(agent.Version, tenantId, envType)
                : null;
    }

    // IMPORTANT NOTE: the request's environment is caller-chosen, so a draft never reaches Live queues.
    private static QueueRunClaim CreateGrant(
        WorkspaceAPIs.Entities.FlowVersion version,
        Guid tenantId,
        ConfigureEnvironmentType envType)
        => new(
            tenantId,
            Guid.Empty,
            version.FlowId,
            version.Id,
            version.IsPublished ? envType : ConfigureEnvironmentType.Dev,
            new HashSet<Guid> { version.FlowId });
}
