namespace WorkspaceAPIs.Controllers;

[Authorize]
[ApiController]
[Route("assist/chat-automations")]
public class ChatAutomationsController : BaseApiController
{
    private readonly IChatAutomationsService _chatAutomationsService;

    public ChatAutomationsController(IChatAutomationsService chatAutomationsService)
    {
        _chatAutomationsService = chatAutomationsService;
    }

    /// <summary>
    /// Retrieves list of the conversation's automations.
    /// </summary>
    [HttpGet("list/{conversationId}")]
    public async Task<ActionResult<ServiceResponse<IEnumerable<ChatAutomationDto>>>> GetChatAutomations(Guid conversationId)
    {
        var accessToken = GetJwtOfRequestUtil.GetJwtOfRequest(HttpContext) ?? string.Empty;
        return ResultHelper(await _chatAutomationsService.GetChatAutomationsAsync(conversationId, accessToken));
    }

    /// <summary>
    /// Retrieves what the LLM Pipeline needs to run an automation.
    /// </summary>
    [HttpGet("{chatAutomationId}/run-context")]
    public async Task<ActionResult<ServiceResponse<ChatAutomationRunContextDto>>> GetChatAutomationRunContext(Guid chatAutomationId)
    {
        return ResultHelper(await _chatAutomationsService.GetChatAutomationRunContextAsync(chatAutomationId));
    }

    /// <summary>
    /// Retrieves one Latest run file of an automation.
    /// </summary>
    [HttpGet("{chatAutomationId}/latest-run/file")]
    public async Task<ActionResult<ServiceResponse<ChatAutomationRunContentDto>>> GetChatAutomationRunFile(Guid chatAutomationId, [FromQuery] string outputName)
    {
        var accessToken = GetJwtOfRequestUtil.GetJwtOfRequest(HttpContext) ?? string.Empty;
        return ResultHelper(await _chatAutomationsService.GetChatAutomationRunFileAsync(chatAutomationId, outputName, accessToken));
    }

    /// <summary>
    /// Inserts a new chat automation, replacing any that covers the same files.
    /// </summary>
    [HttpPost]
    public async Task<ActionResult<ServiceResponse<ChatAutomationDto>>> InsertChatAutomation([FromBody] InsertChatAutomationDto insertChatAutomationDto)
    {
        return ResultHelper(await _chatAutomationsService.InsertChatAutomationAsync(insertChatAutomationDto));
    }

    /// <summary>
    /// Runs an automation on current data.
    /// </summary>
    [HttpPost("{chatAutomationId}/run")]
    public async Task<ActionResult<ServiceResponse<ChatAutomationRunDto>>> RunChatAutomation(Guid chatAutomationId)
    {
        var accessToken = GetJwtOfRequestUtil.GetJwtOfRequest(HttpContext) ?? string.Empty;
        return ResultHelper(await _chatAutomationsService.RunChatAutomationAsync(chatAutomationId, accessToken));
    }
}
