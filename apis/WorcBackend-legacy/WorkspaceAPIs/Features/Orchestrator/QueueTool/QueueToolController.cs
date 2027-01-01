using WorkspaceAPIs.Features.Tools.Helpers;

namespace WorkspaceAPIs.Controllers;

[Route("queue/tool")]
[ApiController]
[Authorize]
public class QueueToolController : BaseApiController
{
    private readonly IQueueTableService _queueTableService;
    private readonly IQueueWorkItemService _queueWorkItemService;
    private readonly IUnitOfWork _unitOfWork;
    private readonly ICurrentTenantService _currentTenantService;
    private readonly IResourceUserAccessService _resourceUserAccessService;
    private readonly EnvironmentConfig _environmentConfig;

    public QueueToolController(
        IQueueTableService queueTableService,
        IQueueWorkItemService queueWorkItemService,
        IUnitOfWork unitOfWork,
        ICurrentTenantService currentTenantService,
        IResourceUserAccessService resourceUserAccessService,
        EnvironmentConfig environmentConfig)
    {
        _queueTableService = queueTableService;
        _queueWorkItemService = queueWorkItemService;
        _unitOfWork = unitOfWork;
        _currentTenantService = currentTenantService;
        _resourceUserAccessService = resourceUserAccessService;
        _environmentConfig = environmentConfig;
    }

    /// <summary>
    /// Retrieves a queue by name for an agent queue tool call.
    /// </summary>
    [HttpGet("by-name/{queueName}")]
    [AllowVoiceWorker]
    public async Task<ActionResult<ServiceResponse<QueuesTableDto>>> GetQueueByName(string queueName)
    {
        var scopeError = await ValidateToolScopeAsync(QueuesToolHelpers.GetQueueAction);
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
        var scopeError = await ValidateToolScopeAsync(
            QueuesToolHelpers.GetWorkItemByIdAction,
            QueuesToolHelpers.UpdateWorkItemAction);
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
        var scopeError = await ValidateToolScopeAsync(QueuesToolHelpers.CreateWorkItemAction);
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
        var scopeError = await ValidateToolScopeAsync(QueuesToolHelpers.GetWorkItemsAction);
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
        var scopeError = await ValidateToolScopeAsync(QueuesToolHelpers.GetNextWorkItemAction);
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
        var scopeError = await ValidateToolScopeAsync(QueuesToolHelpers.UpdateWorkItemAction);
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
        var scopeError = await ValidateToolScopeAsync(QueuesToolHelpers.RouteWorkItemAction);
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
        var scopeError = await ValidateToolScopeAsync(QueuesToolHelpers.DeleteWorkItemAction);
        if (scopeError is not null)
        {
            return scopeError;
        }

        return ResultHelper(await _queueWorkItemService.RemoveWorkItemAsync(workItemId));
    }

    private async Task<ActionResult?> ValidateToolScopeAsync(params string[] actions)
    {
        var allowedActions = QueueAccessHelpers.GetToolAllowedActions(HttpContext);
        if (allowedActions is null || !allowedActions.Contains(actions[0]))
        {
            return PlainTextError(403, "This queue action is not enabled for the agent.");
        }

        var grant = await QueueToolGrantHelpers.ResolveAsync(
            HttpContext,
            _unitOfWork,
            _resourceUserAccessService,
            _environmentConfig,
            _currentTenantService.CurrentTenantId,
            _currentTenantService.CurrentEnvType,
            actions);
        if (grant is null)
        {
            return PlainTextError(403, "This agent's queue action is not available to you.");
        }

        var agentQueueIds = await QueueAccessHelpers.ApplyAgentGrantAsync(
            HttpContext,
            _unitOfWork,
            grant,
            _currentTenantService.CurrentEnvType);
        if (agentQueueIds.Count == 0)
        {
            return PlainTextError(403, "No queues are available to this agent under Agent access.");
        }

        return null;
    }
}
