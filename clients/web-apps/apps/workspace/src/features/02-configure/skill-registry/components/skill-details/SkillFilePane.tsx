import { CodeEditor } from "@avplatform/ui-editors";
import { LockedActionTooltip } from "@avplatform/ui/action-lock";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
import { useShowAlertHandler } from "@avplatform/ui/hooks";
import { cn } from "@avplatform/ui/lib";
import {
  SEGMENTED_TABS_LIST_CLASS,
  SEGMENTED_TABS_TRIGGER_CLASS,
  Tabs,
  TabsList,
  TabsTrigger,
} from "@avplatform/ui/tabs";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { CodeIcon, TrashIcon } from "@phosphor-icons/react";
import { useEffect, useMemo, useState } from "react";

import { SkillFileDto } from "../../dtos/skill-file.dto";
import { useDeleteSkillFile } from "../../hooks/useDeleteSkillFile.hook";
import { useFetchSkillFile } from "../../hooks/useFetchSkillFile.hook";
import { useSaveSkillFile } from "../../hooks/useSaveSkillFile.hook";
import { useSkillFileRunnable } from "../../hooks/useSkillFileRunnable.hook";
import { getSkillFileLanguage, isMarkdownSkillFile } from "../../utils/skill-file-language.util";
import { validateSkillFileContent } from "../../utils/skill-file-path.util";
import { SkillFileRunnableDialog } from "./SkillFileRunnableDialog";
import { SkillMarkdownPreview } from "./SkillMarkdownPreview";

type SkillFilePaneProps = {
  skillId: string;
  file: SkillFileDto;
  canManageFiles: boolean;
  locked: boolean;
  isGlobalLibrary: boolean;
  onDirtyChange: (isDirty: boolean) => void;
  onDeleted: (fileName: string) => void;
};

/**
 * Read-only viewer or syntax-highlighted editor for the selected skill file.
 */
export const SkillFilePane = ({
  skillId,
  file,
  canManageFiles,
  locked,
  isGlobalLibrary,
  onDirtyChange,
  onDeleted,
}: SkillFilePaneProps) => {
  const { showCustomAlertDialog } = useShowAlertHandler();
  const { data, isLoading, isError, error } = useFetchSkillFile(skillId, file.id);
  const saveMutation = useSaveSkillFile(skillId);
  const deleteMutation = useDeleteSkillFile(skillId);
  const { canMarkRunnable: hasScriptRole, isSuperAdmin } = useSkillFileRunnable(skillId);

  const isMarkdown = isMarkdownSkillFile(file.fileName);
  const canEdit = canManageFiles && !locked;
  const isPython =
    file.fileName.toLowerCase().endsWith(".py") || file.fileType?.toLowerCase() === "python";
  const canMarkRunnable = canManageFiles && hasScriptRole && (!isGlobalLibrary || isSuperAdmin);

  const savedContent = data?.data?.content ?? "";
  const [draft, setDraft] = useState<string | null>(null);
  const [mode, setMode] = useState<"edit" | "preview">("preview");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [showRunnableDialog, setShowRunnableDialog] = useState(false);

  const editorValue = draft ?? savedContent;
  const isPreview = !canEdit || mode === "preview";
  const isDirty = !isLoading && draft !== null && draft !== savedContent;

  useEffect(() => {
    onDirtyChange(isDirty);
  }, [isDirty, onDirtyChange]);

  useEffect(() => {
    return () => onDirtyChange(false);
  }, [onDirtyChange]);

  const language = useMemo(() => getSkillFileLanguage(file.fileName), [file.fileName]);

  const handleSave = async () => {
    if (!canEdit || !isDirty) return;
    const contentError = validateSkillFileContent(editorValue);
    if (contentError) {
      setSaveError(contentError);
      return;
    }
    setSaveError(null);
    try {
      await saveMutation.mutateAsync({ fileId: file.id, content: editorValue });
      setDraft(null);
    } catch (saveFailure) {
      setSaveError(getMutationErrorMessage(saveFailure));
    }
  };

  const handleDelete = () => {
    if (!canEdit) return;
    showCustomAlertDialog({
      isDestructive: true,
      confirmActionFn: async () => {
        try {
          await deleteMutation.mutateAsync(file.id);
          onDeleted(file.fileName);
        } catch {
          // The mutation hook displays the backend error.
        }
      },
      confirmBtnText: "Yes, delete",
      title: "Delete file?",
      description: "Are you sure you want to delete this file from the skill?",
      showLoadingOnConfirm: true,
    });
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span className="truncate font-mono text-xs font-medium text-ink">{file.fileName}</span>
          <Badge variant="secondary" className="hidden sm:inline-flex">
            {file.fileType || "Text"}
          </Badge>
          {file.isRunnable && <Badge variant="completed">Runnable</Badge>}
          {isDirty && (
            <span className="inline-flex shrink-0 items-center gap-1 text-[11px] font-medium text-warn">
              <span aria-hidden className="size-1.5 rounded-full bg-warn" />
              Unsaved changes
            </span>
          )}
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          {canEdit && (
            <Tabs value={mode} onValueChange={(value) => setMode(value as "edit" | "preview")}>
              <TabsList className={cn(SEGMENTED_TABS_LIST_CLASS, "h-7")}>
                <TabsTrigger value="edit" className={cn(SEGMENTED_TABS_TRIGGER_CLASS, "text-xs")}>
                  Edit
                </TabsTrigger>
                <TabsTrigger
                  value="preview"
                  className={cn(SEGMENTED_TABS_TRIGGER_CLASS, "text-xs")}
                >
                  Preview
                </TabsTrigger>
              </TabsList>
            </Tabs>
          )}
          {isPython && canMarkRunnable && (
            <LockedActionTooltip>
              <Button
                onClick={() => setShowRunnableDialog(true)}
                variant="ghost"
                size="icon7"
                disabled={locked}
                aria-label={`Script settings for ${file.fileName}`}
              >
                <CodeIcon className="h-4 w-4" />
              </Button>
            </LockedActionTooltip>
          )}
          {canManageFiles && (
            <LockedActionTooltip>
              <Button
                size="xs"
                variant={isDirty ? "default" : "outline"}
                disabled={!isDirty || saveMutation.isPending || !canEdit}
                onClick={handleSave}
              >
                {saveMutation.isPending ? "Saving..." : "Save changes"}
              </Button>
            </LockedActionTooltip>
          )}
          {canManageFiles && (
            <LockedActionTooltip>
              <Button
                variant="caution"
                size="icon7"
                disabled={deleteMutation.isPending || !canEdit}
                onClick={handleDelete}
                aria-label={`Delete ${file.fileName}`}
              >
                <TrashIcon className="h-4 w-4" />
              </Button>
            </LockedActionTooltip>
          )}
        </div>
      </div>

      {saveError && (
        <div
          role="alert"
          className="border-b border-bad/30 bg-bad/10 px-3 py-2 text-xs font-medium text-bad"
        >
          {saveError}
        </div>
      )}

      {isLoading ? (
        <div className="grid flex-1 place-items-center p-6 text-sm text-muted-foreground">
          Loading file...
        </div>
      ) : isError ? (
        <div className="p-4 text-sm text-bad">{error?.toString() ?? "Failed to load file"}</div>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          {isMarkdown && isPreview ? (
            <SkillMarkdownPreview content={editorValue} />
          ) : (
            <CodeEditor
              value={editorValue}
              onChange={(value) => {
                setSaveError(null);
                setDraft(value);
              }}
              language={language}
              placeholder=""
              disabled={isPreview || saveMutation.isPending}
              className="min-h-full rounded-none border-0"
            />
          )}
        </div>
      )}

      {showRunnableDialog && (
        <SkillFileRunnableDialog
          skillId={skillId}
          file={file}
          onClose={() => setShowRunnableDialog(false)}
        />
      )}
    </div>
  );
};
