import { Input, Switch } from "@avplatform/ui";
import { IconTile } from "@avplatform/ui/icon-tile";
import { CodeIcon } from "@phosphor-icons/react";
import { useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FormField } from "@/components/card-dialog/FormField";

import { SkillFileDto } from "../../dtos/skill-file.dto";
import { useSkillFileRunnable } from "../../hooks/useSkillFileRunnable.hook";

// IMPORTANT NOTE: mirrors SkillScript:MaxTimeoutSeconds on the Workspace API.
const MAX_TIMEOUT_SECONDS = 120;
const DEFAULT_TIMEOUT_SECONDS = 60;

/**
 * Card dialog that marks a Python skill file runnable and states its packages and timeout.
 */
export const SkillFileRunnableDialog = ({
  skillId,
  file,
  onClose,
}: {
  skillId: string;
  file: SkillFileDto;
  onClose: () => void;
}) => {
  const { isPending, save } = useSkillFileRunnable(skillId);
  const [isRunnable, setIsRunnable] = useState(file.isRunnable);
  const [packages, setPackages] = useState(file.runnablePackages ?? "");
  const [timeoutSeconds, setTimeoutSeconds] = useState(
    String(file.runnableTimeoutSeconds ?? DEFAULT_TIMEOUT_SECONDS),
  );

  const timeout = Number(timeoutSeconds);
  const timeoutError =
    isRunnable && (!Number.isInteger(timeout) || timeout < 1 || timeout > MAX_TIMEOUT_SECONDS)
      ? `Use a whole number between 1 and ${MAX_TIMEOUT_SECONDS}.`
      : null;

  const handleSave = () => {
    if (timeoutError) return;
    save(
      {
        fileId: file.id,
        dto: {
          isRunnable,
          runnablePackages: isRunnable ? packages : null,
          runnableTimeoutSeconds: isRunnable ? timeout : null,
        },
      },
      { onSuccess: onClose },
    );
  };

  return (
    <CardDialog
      isOpen
      onClose={onClose}
      isDismissLocked={isPending}
      mark={<IconTile Icon={CodeIcon} size="lg" className="size-12 rounded-lg [&>svg]:size-6" />}
      eyebrow="Skill script"
      title={file.fileName}
      footer={
        <>
          <span className="text-xs text-muted-foreground">
            {isRunnable ? "Chat may run this script." : "This file stays text only."}
          </span>
          <div className="flex shrink-0 items-center gap-2">
            <CardDialogButton onClick={onClose} disabled={isPending}>
              Cancel
            </CardDialogButton>
            <CardDialogButton
              variant="primary"
              onClick={handleSave}
              disabled={isPending || Boolean(timeoutError)}
              isBusy={isPending}
            >
              Save changes
            </CardDialogButton>
          </div>
        </>
      }
    >
      <div className="space-y-4">
        <div className="flex items-center justify-between gap-4 rounded-lg border border-line px-3 py-2.5">
          <div>
            <div className="text-[12.5px] font-semibold text-ink-2">Runnable in chat</div>
            <p className="mt-0.5 text-xs text-muted-foreground">
              The assistant may run this Python file when the skill is loaded.
            </p>
          </div>
          <Switch
            checked={isRunnable}
            onCheckedChange={setIsRunnable}
            aria-label="Runnable in chat"
          />
        </div>
        {isRunnable && (
          <>
            <FormField
              htmlFor="runnable-packages"
              label="Packages"
              isOptional
              hint="Comma-separated packages the sandbox preinstalls, such as openpyxl or python-docx."
            >
              <Input
                id="runnable-packages"
                value={packages}
                maxLength={500}
                onChange={(event) => setPackages(event.target.value)}
                placeholder="openpyxl, python-docx"
              />
            </FormField>
            <FormField htmlFor="runnable-timeout" label="Timeout (seconds)" error={timeoutError}>
              <Input
                id="runnable-timeout"
                inputMode="numeric"
                value={timeoutSeconds}
                onChange={(event) => setTimeoutSeconds(event.target.value)}
                placeholder={String(DEFAULT_TIMEOUT_SECONDS)}
              />
            </FormField>
          </>
        )}
      </div>
    </CardDialog>
  );
};
