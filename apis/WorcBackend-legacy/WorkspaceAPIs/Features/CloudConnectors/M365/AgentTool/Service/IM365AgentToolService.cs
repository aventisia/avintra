namespace WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;

public interface IM365AgentToolService
{
    /// <summary>
    /// Runs one Microsoft 365 action for an agent, limited to what the saved agent allows.
    /// </summary>
    /// <param name="request">The agent, tool, action, address and model arguments.</param>
    /// <returns>A task that represents the asynchronous operation. The task result contains the action result or why it was refused.</returns>
    Task<ServiceResponse<CloudConnectorResDto>> RunAgentToolAsync(M365AgentToolReqDto request);
}
