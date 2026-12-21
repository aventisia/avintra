import { Input } from "@avplatform/ui";
import { IconTile } from "@avplatform/ui/icon-tile";
import { cn } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import {
  SEGMENTED_TABS_LIST_CLASS,
  SEGMENTED_TABS_TRIGGER_CLASS,
  Tabs,
  TabsList,
  TabsTrigger,
} from "@avplatform/ui/tabs";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { FilePlusIcon } from "@phosphor-icons/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FormField } from "@/components/card-dialog/FormField";
import { StatusLine } from "@/components/card-dialog/StatusLine";
import { pluralize } from "@/utils/pluralize.util";

import { registerSkillFile } from "../../apis/skill-registry-file.apis";
import { validateSkillFilePath } from "../../utils/skill-file-path.util";
import { invalidateSkillQueries } from "../../utils/skill-query.util";
import {
  FileDropZone,
  FileQueueList,
  UploadProgressSummary,
  useFileUploadQueue,
} from "./file-upload";

const MAX_SKILL_FILES = 100;

/**
 * Card dialog that creates a text file by relative path or uploads files and folders.
 */
export const SkillAddFileForm = ({
  skillId,
  skillName,
  existingFileNames,
  onCompleted,
}: {
  skillId: string;
  skillName: string;
  existingFileNames: string[];
  onCompleted: (addedFileNames?: string[]) => void;
}) => {
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"new" | "upload">("new");
  const [newFilePath, setNewFilePath] = useState("");
  const [newFileError, setNewFileError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const {
    fileQueue,
    activeFileId,
    activeFile,
    isPending: isQueuePending,
    completedCount,
    queuedCount,
    totalCount,
    hasInvalidFiles,
    onDropFiles,
    handleRemoveFile,
    setActive,
    markCompleted,
    markFailed,
  } = useFileUploadQueue({
    existingPaths: existingFileNames,
    existingFileCount: existingFileNames.length,
  });

  const createMutation = useMutation({
    mutationFn: (fileName: string) => registerSkillFile(skillId, { fileName, content: "" }),
  });

  const uploadMutation = useMutation({
    mutationFn: async () => {
      const queuedItems = fileQueue.filter((item) => item.status === "queued");
      const addedFileNames: string[] = [];
      let failureCount = 0;

      for (const fileItem of queuedItems) {
        setActive(fileItem.id);
        try {
          await registerSkillFile(skillId, {
            fileName: fileItem.relativePath,
            content: fileItem.content,
          });
          markCompleted(fileItem.id);
          addedFileNames.push(fileItem.relativePath);
        } catch (error) {
          markFailed(fileItem.id, getMutationErrorMessage(error));
          failureCount += 1;
        }
      }

      return { addedFileNames, failureCount, successCount: addedFileNames.length };
    },
    onSuccess: ({ addedFileNames, failureCount, successCount }) => {
      invalidateSkillQueries(queryClient, skillId);
      if (failureCount === 0) {
        toast.success(`${successCount} file(s) added to ${skillName} successfully`);
        onCompleted(addedFileNames);
      } else if (successCount > 0) {
        toast.warning(
          `${successCount} file(s) succeeded, ${failureCount} file(s) failed. Check status above.`,
        );
      } else {
        setSubmitError("Files failed to upload. Please check the errors above.");
        toast.error("Files failed to upload. Please check the errors.");
      }
    },
  });

  const isBusy = createMutation.isPending || uploadMutation.isPending || isQueuePending;
  const isUploadMode = mode === "upload";
  const fileCount = fileQueue.length;

  const handleClose = () => {
    if (!isBusy) onCompleted();
  };

  const handleCreate = async () => {
    if (isBusy) return;
    const trimmedPath = newFilePath.trim();
    const pathError = validateSkillFilePath(trimmedPath, existingFileNames);
    if (pathError) {
      setNewFileError(pathError);
      return;
    }
    if (existingFileNames.length >= MAX_SKILL_FILES) {
      setNewFileError(`A skill can have at most ${MAX_SKILL_FILES} files.`);
      return;
    }

    setNewFileError(null);
    setSubmitError(null);
    try {
      await createMutation.mutateAsync(trimmedPath);
      invalidateSkillQueries(queryClient, skillId);
      toast.success(`File ${trimmedPath} created`);
      onCompleted([trimmedPath]);
    } catch (error) {
      const message = getMutationErrorMessage(error);
      setNewFileError(message);
      setSubmitError(message);
    }
  };

  const handleUpload = async () => {
    if (isBusy) return;
    if (hasInvalidFiles) {
      setSubmitError("Fix or remove invalid files before uploading.");
      return;
    }
    if (queuedCount === 0) return;
    setSubmitError(null);
    try {
      await uploadMutation.mutateAsync();
    } catch (error) {
      setSubmitError(getMutationErrorMessage(error));
    }
  };

  const primaryDisabled = isUploadMode ? queuedCount === 0 || hasInvalidFiles : !newFilePath.trim();

  return (
    <CardDialog
      isOpen
      onClose={handleClose}
      isDismissLocked={isBusy}
      isOutsideClickLocked={isUploadMode && fileCount > 0}
      widthClassName="w-[min(42rem,calc(100vw-2rem))]"
      mark={
        <IconTile Icon={FilePlusIcon} size="lg" className="size-12 rounded-lg [&>svg]:size-6" />
      }
      eyebrow="Add file"
      title={skillName}
      footer={
        <>
          <StatusLine tone={isBusy ? "pending" : "idle"}>
            {isUploadMode
              ? isBusy
                ? `Processing ${completedCount} of ${totalCount}`
                : fileCount > 0
                  ? `${fileCount} ${pluralize(fileCount, "file")} selected`
                  : "No files selected"
              : newFilePath.trim().length > 0
                ? "File ready to create"
                : "Enter a relative path"}
          </StatusLine>
          <div className="flex shrink-0 items-center gap-2">
            <CardDialogButton onClick={handleClose} disabled={isBusy}>
              Cancel
            </CardDialogButton>
            <CardDialogButton
              variant="primary"
              onClick={isUploadMode ? handleUpload : handleCreate}
              disabled={isBusy || primaryDisabled}
              isBusy={isBusy}
            >
              {isBusy ? "Processing" : isUploadMode ? "Upload" : "Create file"}
            </CardDialogButton>
          </div>
        </>
      }
    >
      <div className="space-y-4">
        <Tabs value={mode} onValueChange={(value) => setMode(value as "new" | "upload")}>
          <TabsList className={cn(SEGMENTED_TABS_LIST_CLASS, "w-fit")}>
            <TabsTrigger value="new" className={SEGMENTED_TABS_TRIGGER_CLASS}>
              New file
            </TabsTrigger>
            <TabsTrigger value="upload" className={SEGMENTED_TABS_TRIGGER_CLASS}>
              Upload files
            </TabsTrigger>
          </TabsList>
        </Tabs>

        {submitError && (
          <div
            role="alert"
            className="rounded-md border border-bad/30 bg-bad/10 px-3 py-2 text-xs font-medium text-bad"
          >
            {submitError}
          </div>
        )}

        {!isUploadMode ? (
          <FormField
            htmlFor="skill-new-file-path"
            label="File path"
            error={newFileError}
            hint="Use a relative path with forward slashes, for example references/guide.md. Folders are created automatically."
          >
            <Input
              id="skill-new-file-path"
              value={newFilePath}
              onChange={(event) => {
                setNewFilePath(event.target.value);
                setNewFileError(null);
                setSubmitError(null);
              }}
              placeholder="references/guide.md"
              maxLength={255}
              aria-invalid={Boolean(newFileError)}
            />
          </FormField>
        ) : (
          <>
            <FileDropZone onDropFiles={onDropFiles} isDisabled={isBusy} />
            {fileCount > 0 && isQueuePending && (
              <UploadProgressSummary
                completedCount={completedCount}
                totalCount={totalCount}
                activeFileName={activeFile?.relativePath}
                activeStageMessage={activeFile?.stageMessage}
              />
            )}
            <FileQueueList
              files={fileQueue}
              activeFileId={activeFileId}
              isPending={isBusy}
              onRemove={handleRemoveFile}
            />
          </>
        )}
      </div>
    </CardDialog>
  );
};
