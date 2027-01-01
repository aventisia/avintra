namespace WorkspaceAPIs.Services;

public partial class FlowVersionHistoryService
{
    public async Task<Guid?> SaveWithRestorePointAsync(
        FlowVersion flowVersion,
        FlowVersionHistory? restorePoint,
        bool isNewDraft)
    {
        var touchedHistories = new List<FlowVersionHistory>();

        try
        {
            await _unitOfWork.ExecuteInTransactionAsync(async () =>
            {
                // IMPORTANT NOTE: a new draft has no id anyone else holds, so two changes to one published
                // version are serialized on the automation.
                await _unitOfWork.AcquireAdvisoryLockAsync(FlowVersionHistoryHelpers.HistoryLockKey(
                    isNewDraft ? flowVersion.FlowId : flowVersion.Id));

                if (isNewDraft && await _unitOfWork.FlowVersionRepo
                        .GetByConditionAsync(v => v.FlowId == flowVersion.FlowId
                            && v.VersionNumber >= flowVersion.VersionNumber)
                        .AnyAsync())
                {
                    throw new DbUpdateConcurrencyException("Another draft was created first.");
                }

                var now = DateTimeOffset.UtcNow;
                if (restorePoint != null)
                {
                    restorePoint.IsRestorePoint = true;
                    restorePoint.FlowVersionId = flowVersion.Id;
                    restorePoint.CreatedByUserId = restorePoint.LastModifiedByUserId = _userId;
                    restorePoint.CreatedOn = now;
                    await _unitOfWork.FlowVersionHistoryRepo.InsertAsync(restorePoint);
                    touchedHistories.Add(restorePoint);
                }

                // IMPORTANT NOTE: a run takes the newest entry, so the new content has to be dated after
                // the restore point.
                var snapshot = new FlowVersionHistory
                {
                    FlowVersionId = flowVersion.Id,
                    ReactFlowObject = flowVersion.ReactFlowObject,
                    FlowVariablesObject = flowVersion.FlowVariablesObject,
                    InputOutputObject = flowVersion.InputOutputObject,
                    CreatedByUserId = _userId,
                    LastModifiedByUserId = _userId,
                    CreatedOn = now.AddMilliseconds(1),
                };
                await _unitOfWork.FlowVersionHistoryRepo.InsertAsync(snapshot);
                touchedHistories.Add(snapshot);

                flowVersion.LastModifiedByUserId = _userId;
                flowVersion.LastModifiedOn = now;
                if (isNewDraft)
                    await _unitOfWork.FlowVersionRepo.InsertAsync(flowVersion);
                else
                    _unitOfWork.FlowVersionRepo.Update(flowVersion);

                if (!await _unitOfWork.SaveAsync())
                    throw new InvalidOperationException("SaveChanges failed while writing the flow version.");

                await PruneHistoryAsync(flowVersion.Id, touchedHistories);
            });
        }
        catch
        {
            touchedHistories.ForEach(_unitOfWork.FlowVersionHistoryRepo.Detach);
            _unitOfWork.FlowVersionRepo.Detach(flowVersion);
            throw;
        }

        return restorePoint?.Id;
    }
}
