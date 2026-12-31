using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Controllers;

[Route("queue/tool")]
[ApiController]
[Authorize]
public class QueueToolController : BaseApiController
{
    private readonly IQueueTableService _queueTableService;
    private readonly IQueueWorkItemService _queueWorkItemService;

    public QueueToolController(
        IQueueTableService queueTableService,
        IQueueWorkItemService queueWorkItemService)
    {
        _queueTableService = queueTableService;
        _queueWorkItemService = queueWorkItemService;
    }

    /// <summary>
    /// Retrieves a queue by name for an agent queue tool call.
    /// </summary>
    [HttpGet("by-name/{queueName}")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<QueuesTableDto>>> GetQueueByName(string queueName)
    {
        var scopeError = ValidateToolScope(QueuesToolHelpers.GetQueueAction);
        if (scopeError is not null)
        {
            return scopeError;
        }

        return ResultHelper(await _queueTableService.GetQueueByNameAsync(queueName));
    }

    /// <summary>
    /// Retrieves one work item by its identifier for an agent queue tool call.
    /// </summary>
    [HttpGet("workitem/{workItemId:guid}")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<QueueWorkItemDto>>> GetWorkItemById(Guid workItemId)
    {
        var scopeError = ValidateToolScope(QueuesToolHelpers.GetWorkItemByIdAction);
        if (scopeError is not null)
        {
            return scopeError;
        }

        return ResultHelper(await _queueWorkItemService.GetQueueWorkItemByIdAsync(workItemId));
    }

    /// <summary>
    /// Creates a work item for an agent queue tool call.
    /// </summary>
    [HttpPost("workitem")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<QueueWorkItemDto>>> InsertWorkItems([FromBody] QueueWorkItemDto queueWorkItemDto)
    {
        var scopeError = ValidateToolScope(QueuesToolHelpers.CreateWorkItemAction);
        if (scopeError is not null)
        {
            return scopeError;
        }

        return ResultHelper(await _queueWorkItemService.InsertWorkItemsAsync(queueWorkItemDto));
    }

    /// <summary>
    /// Retrieves filtered work items for an agent queue tool call.
    /// </summary>
    [HttpPost("workitem/list")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<IEnumerable<QueueWorkItemDto>>>> GetQueueWorkItems([FromBody] QueueFilterRequestDto queueFilterRequestDto)
    {
        var scopeError = ValidateToolScope(QueuesToolHelpers.GetWorkItemsAction);
        if (scopeError is not null)
        {
            return scopeError;
        }

        return ResultHelper(await _queueWorkItemService.GetQueueWorkItemsAsync(queueFilterRequestDto));
    }

    /// <summary>
    /// Claims the next work item for an agent queue tool call.
    /// </summary>
    [HttpPut("workitem/next")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<QueueWorkItemDto>>> GetNextQueueWorkItem([FromBody] QueueFilterRequestDto queueFilterRequestDto)
    {
        var scopeError = ValidateToolScope(QueuesToolHelpers.GetNextWorkItemAction);
        if (scopeError is not null)
        {
            return scopeError;
        }

        return ResultHelper(await _queueWorkItemService.GetNextQueueWorkItemAsync(queueFilterRequestDto));
    }

    /// <summary>
    /// Updates a work item for an agent queue tool call.
    /// </summary>
    [HttpPut("workitem")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<QueueWorkItemDto>>> UpdateWorkItem([FromBody] QueueWorkItemDto queueWorkItemDto)
    {
        var scopeError = ValidateToolScope(QueuesToolHelpers.UpdateWorkItemAction);
        if (scopeError is not null)
        {
            return scopeError;
        }

        return ResultHelper(await _queueWorkItemService.UpdateWorkItemAsync(queueWorkItemDto));
    }

    /// <summary>
    /// Routes a work item for an agent queue tool call.
    /// </summary>
    [HttpPut("workitem/route")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<bool>>> RouteWorkItem([FromBody] RouteQueueWorkItemRequestDto routeQueueWorkItemRequestDto)
    {
        var scopeError = ValidateToolScope(QueuesToolHelpers.RouteWorkItemAction);
        if (scopeError is not null)
        {
            return scopeError;
        }

        return ResultHelper(await _queueWorkItemService.RouteWorkItemAsync(routeQueueWorkItemRequestDto));
    }

    /// <summary>
    /// Deletes a work item for an agent queue tool call.
    /// </summary>
    [HttpDelete("workitem/{workItemId:guid}")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<bool>>> DeleteWorkItem(Guid workItemId)
    {
        var scopeError = ValidateToolScope(QueuesToolHelpers.DeleteWorkItemAction);
        if (scopeError is not null)
        {
            return scopeError;
        }

        return ResultHelper(await _queueWorkItemService.RemoveWorkItemAsync(workItemId));
    }

    private ActionResult? ValidateToolScope(string action)
    {
        var allowedActions = QueueAccessHelpers.GetToolAllowedActions(HttpContext);
        if (allowedActions is null || !allowedActions.Contains(action))
        {
            return PlainTextError(403, "This queue action is not enabled for the agent.");
        }

        var allowedQueues = QueueAccessHelpers.GetToolAllowedQueueNames(HttpContext);
        if (allowedQueues is null || allowedQueues.Count == 0)
        {
            return PlainTextError(403, "No queues are selected for the agent.");
        }

        return null;
    }
}
