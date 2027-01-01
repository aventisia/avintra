namespace WorkspaceAPIs.Features.Tools.Helpers;

/// <summary>
/// Describes the built-in Queues tool and its model-callable actions.
/// </summary>
public static class QueuesToolHelpers
{
    public const string ToolName = "avintra_queues";
    public const string GetQueueAction = "get_queue";
    public const string CreateWorkItemAction = "create_work_item";
    public const string GetWorkItemsAction = "get_work_items";
    public const string GetNextWorkItemAction = "get_next_work_item";
    public const string GetWorkItemByIdAction = "get_work_item_by_id";
    public const string UpdateWorkItemAction = "update_work_item";
    public const string RouteWorkItemAction = "route_work_item";
    public const string DeleteWorkItemAction = "delete_work_item";

    public static readonly Guid ToolId = Guid.Parse("1b3c9e0a-6f2d-4a7b-9c1e-5d8f0a2b4c6e");

    /// <summary>
    /// Returns whether the name belongs to the built-in Queues tool.
    /// </summary>
    public static bool IsQueuesToolName(string? name)
        => string.Equals(name?.Trim(), ToolName, StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// Gets the operations the built-in Queues tool exposes.
    /// </summary>
    public static List<UsableToolOperationDto> GetOperations() =>
    [
        Operation(GetQueueAction, "Get Queue", "Retrieves the details of a queue by name."),
        Operation(CreateWorkItemAction, "Create Work Item", "Creates a new work item in a queue."),
        Operation(GetWorkItemsAction, "Get Work Items", "Retrieves work items from a queue using status, sort, filter, top and skip."),
        Operation(GetNextWorkItemAction, "Get Next Work Item", "Claims the next pending work item from a FIFO queue and marks it in progress."),
        Operation(GetWorkItemByIdAction, "Get Work Item By ID", "Retrieves one work item by its unique identifier."),
        Operation(UpdateWorkItemAction, "Update Work Item", "Updates only the supplied fields or status of a work item."),
        Operation(RouteWorkItemAction, "Route Work Item", "Routes a work item to another queue."),
        Operation(DeleteWorkItemAction, "Delete Work Item", "Deletes a work item permanently."),
    ];

    private static UsableToolOperationDto Operation(string operationId, string summary, string description) => new()
    {
        OperationId = operationId,
        Summary = summary,
        Description = description,
        IsVerified = true,
    };
}
