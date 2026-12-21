type UploadProgressSummaryProps = {
  completedCount: number;
  totalCount: number;
  activeFileName?: string;
  activeStageMessage?: string;
};

/**
 * Shows overall upload progress and the currently active file's stage.
 */
export const UploadProgressSummary = ({
  completedCount,
  totalCount,
  activeFileName,
  activeStageMessage,
}: UploadProgressSummaryProps) => (
  <div className="rounded-lg border border-line bg-selected p-3">
    <p className="text-xs font-medium text-primary-text">
      Progress: {completedCount}/{totalCount} completed
    </p>
    {activeFileName && (
      <p className="mt-1 text-xs text-primary-text">
        {activeFileName} - {activeStageMessage}
      </p>
    )}
  </div>
);
