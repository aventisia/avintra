namespace WorkspaceAPIs.Services;

public partial interface IFlowVersionHistoryService
{
    /// <summary>
    /// Saves a version's new content, with the history entry runs use and, before it, a restore point
    /// holding what is replaced. Throws <c>DbUpdateConcurrencyException</c> when the version changed
    /// since it was read.
    /// </summary>
    Task<Guid?> SaveWithRestorePointAsync(
        FlowVersion flowVersion,
        FlowVersionHistory? restorePoint,
        bool isNewDraft);
}
