import { LockedActionTooltip, useActionLock } from "@avplatform/ui/action-lock";
import { Button } from "@avplatform/ui/buttons";
import { useShowAlertHandler } from "@avplatform/ui/hooks";
import { toast } from "@avplatform/ui/sonner";
import { CircleNotchIcon, CodeIcon, TrashIcon } from "@phosphor-icons/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { deleteSkillFile } from "../../apis/skill-registry-file.apis";
import { DATA_QUERY_KEY, DETAIL_DATA_QUERY_KEY } from "../../constants";
import { SkillFileDto } from "../../dtos/skill-file.dto";
import { SkillTableDto } from "../../dtos/skill-table.dto";
import { ComponentTypeEnum } from "../../enums/component-type.enum";
import { useSkillFileRunnable } from "../../hooks/useSkillFileRunnable.hook";
import { SkillFileRunnableDialog } from "./SkillFileRunnableDialog";

interface SkillFilesTableRowActionProps {
  row: SkillFileDto;
  skillId: string;
  skill?: SkillTableDto;
}

export const SkillFilesTableRowAction = ({
  row,
  skillId,
  skill,
}: SkillFilesTableRowActionProps) => {
  const queryClient = useQueryClient();
  const { showCustomAlertDialog } = useShowAlertHandler();
  const { locked } = useActionLock();
  const { canMarkRunnable: hasScriptRole, isSuperAdmin } = useSkillFileRunnable(skillId);
  const [showRunnableDialog, setShowRunnableDialog] = useState(false);

  const isGlobalLibrary = skill?.type === ComponentTypeEnum.Platform && skill.isGlobal === true;
  const canMarkRunnable = hasScriptRole && (!isGlobalLibrary || isSuperAdmin);

  const isPython =
    row.fileName.toLowerCase().endsWith(".py") || row.fileType?.toLowerCase() === "python";

  const { mutate: deleteFile, isPending } = useMutation({
    mutationFn: async () => {
      await deleteSkillFile(skillId, row.id);
    },
    onSuccess: () => {
      toast.success("File deleted successfully");
      queryClient.invalidateQueries({
        queryKey: [...DETAIL_DATA_QUERY_KEY, skillId],
      });
      queryClient.invalidateQueries({
        queryKey: DATA_QUERY_KEY,
      });
    },
    onError: (error) => {
      toast.error((error as Error).message || "Failed to delete file");
    },
  });

  return (
    <>
      <div className="flex items-center gap-1">
        {isPython && canMarkRunnable && (
          <LockedActionTooltip>
            <Button
              onClick={() => setShowRunnableDialog(true)}
              variant="ghost"
              size="icon7"
              disabled={locked}
              aria-label={`Script settings for ${row.fileName}`}
            >
              <CodeIcon className="h-4 w-4" />
            </Button>
          </LockedActionTooltip>
        )}
        <Button
          onClick={() => {
            showCustomAlertDialog({
              confirmActionFn: () => deleteFile(),
              confirmBtnText: "Yes, delete",
              title: "Delete file?",
              description: "Are you sure you want to delete this file from the skill?",
            });
          }}
          variant="caution"
          size="icon7"
          disabled={isPending || locked}
        >
          {isPending ? (
            <CircleNotchIcon className="h-4 w-4 animate-spin" />
          ) : (
            <TrashIcon className="h-4 w-4" />
          )}
        </Button>
      </div>
      {showRunnableDialog && (
        <SkillFileRunnableDialog
          skillId={skillId}
          file={row}
          onClose={() => setShowRunnableDialog(false)}
        />
      )}
    </>
  );
};
