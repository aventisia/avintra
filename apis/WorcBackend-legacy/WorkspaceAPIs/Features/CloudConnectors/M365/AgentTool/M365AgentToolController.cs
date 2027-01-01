namespace WorkspaceAPIs.Features.CloudConnectors.M365.AgentTool;

[Route("cloud-connector/m365/agent-tool")]
[ApiController]
[Authorize]
public class M365AgentToolController : BaseApiController
{
    private readonly IM365AgentToolService _m365AgentToolService;

    public M365AgentToolController(IM365AgentToolService m365AgentToolService)
    {
        _m365AgentToolService = m365AgentToolService;
    }

    /// <summary>
    /// Runs one Microsoft 365 action with the credential, actions and addresses saved on the agent.
    /// </summary>
    [HttpPost("run")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<CloudConnectorResDto>>> RunAgentTool([FromBody] M365AgentToolReqDto request)
    {
        return ResultHelper(await _m365AgentToolService.RunAgentToolAsync(request));
    }
}
