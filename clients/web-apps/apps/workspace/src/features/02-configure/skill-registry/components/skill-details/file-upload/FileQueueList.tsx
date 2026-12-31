import { Button } from "@avplatform/ui/buttons";
import { cn } from "@avplatform/ui/lib";
import { TrashIcon } from "@phosphor-icons/react";

import type { FileQueueItem } from "./file-upload.type";
import { formatFileSize, getStatusColor, getStatusIcon } from "./file-upload.util";

type FileQueueListProps = {
  files: FileQueueItem[];
  activeFileId: string | null;
  isPending: boolean;
  onRemove: (id: string) => void;
};

/**
 * Renders the list of queued, in-progress and completed upload files.
 */
export const FileQueueList = ({ files, activeFileId, isPending, onRemove }: FileQueueListProps) => {
  if (files.length === 0) return null;

  return (
    <div className="flex flex-col gap-2">
      <h4 className="ml-1 text-sm font-medium text-ink-2">Files ({files.length})</h4>
      <div className="flex flex-col gap-2">
        {files.map((fileItem) => (
          <FileQueueRow
            key={fileItem.id}
            fileItem={fileItem}
            isActive={fileItem.id === activeFileId}
            isPending={isPending}
            onRemove={onRemove}
          />
        ))}
      </div>
    </div>
  );
};

type FileQueueRowProps = {
  fileItem: FileQueueItem;
  isActive: boolean;
  isPending: boolean;
  onRemove: (id: string) => void;
};

const FileQueueRow = ({ fileItem, isActive, isPending, onRemove }: FileQueueRowProps) => {
  const isInFlight = fileItem.status === "registering";

  return (
    <div
      className={cn(
        "flex items-center justify-between rounded-xl p-2 px-2.5",
        isActive ? "border border-line bg-selected" : "bg-muted",
      )}
    >
      <div className="flex flex-1 items-center gap-3">
        <div className="flex size-9 shrink-0 items-center justify-center rounded-full border border-line bg-surface">
          {getStatusIcon(fileItem.status)}
        </div>
        <div className="flex min-w-0 flex-1 flex-col">
          <p className="max-w-[80%] truncate text-xs font-medium">{fileItem.relativePath}</p>
          <div className="flex flex-wrap items-center gap-2">
            <p className={`text-2xs font-medium ${getStatusColor(fileItem.status)}`}>
              {fileItem.stageMessage}
            </p>
            {fileItem.status === "failed" && fileItem.errorMessage && (
              <p className="text-2xs text-bad">({fileItem.errorMessage})</p>
            )}
            {fileItem.status === "queued" && (
              <p className="text-2xs text-muted-foreground">{formatFileSize(fileItem.file.size)}</p>
            )}
          </div>
        </div>
      </div>
      <Button
        type="button"
        onClick={() => onRemove(fileItem.id)}
        variant="caution"
        size="icon7"
        className={cn(isInFlight || isPending ? "hidden" : "flex")}
        disabled={isInFlight || isPending}
        aria-label="Remove file"
      >
        <TrashIcon className="h-4 w-4" />
      </Button>
    </div>
  );
};
