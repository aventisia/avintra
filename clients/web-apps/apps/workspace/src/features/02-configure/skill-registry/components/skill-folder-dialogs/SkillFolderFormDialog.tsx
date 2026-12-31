import { FolderGlyph } from "@avplatform/ui/folder-glyph";
import { cn, getFieldInputClassName, getFieldTextareaClassName } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { InfoIcon } from "@phosphor-icons/react";
import { useEffect, useId, useState } from "react";

import { CardDialog } from "@/components/card-dialog/CardDialog";
import { CardDialogButton } from "@/components/card-dialog/CardDialogButton";
import { FormField } from "@/components/card-dialog/FormField";
import { StatusLine } from "@/components/card-dialog/StatusLine";
import { FolderColorPicker } from "@/components/folder/FolderColorPicker";
import { FolderMark } from "@/components/folder/FolderMark";
import {
  FOLDER_DESCRIPTION_MAX_LENGTH,
  FOLDER_NAME_MAX_LENGTH,
} from "@/constants/folder-zod-schema.constant";

import { type SkillScope } from "../../contexts/skill-scope.context";
import { SkillFolderDto } from "../../dtos/skill-folder.dto";
import { useSaveSkillFolder } from "../../hooks/useSaveSkillFolder.hook";
import { useSkillFolderForm } from "../../hooks/useSkillFolderForm.hook";

type SkillFolderFormDialogProps = {
  isOpen: boolean;
  onClose: () => void;
  folders: SkillFolderDto[];
  scope: SkillScope;
  /** Folder to edit; omitted to create one. */
  folder?: SkillFolderDto;
};

/**
 * Create or edit a skill folder's name, color and description.
 */
export const SkillFolderFormDialog = ({
  isOpen,
  onClose,
  folders,
  scope,
  folder,
}: SkillFolderFormDialogProps) => {
  const isEditing = Boolean(folder);
  const isPlatform = folder ? folder.isGlobal : scope === "platform";
  const { form, name, description, color, isNameTaken } = useSkillFolderForm(
    folders,
    isPlatform,
    folder,
  );
  const { saveSkillFolder, isSaving } = useSaveSkillFolder();
  const [submitError, setSubmitError] = useState<string | null>(null);
  const fieldId = useId();
  const formId = `${fieldId}-form`;
  const nameId = `${fieldId}-name`;
  const descriptionId = `${fieldId}-description`;

  const { errors, isDirty } = form.formState;

  useEffect(() => {
    if (!isOpen) setSubmitError(null);
  }, [isOpen]);

  const trimmedName = name.trim();
  const nameError =
    errors.name?.message ??
    (isNameTaken ? `A folder named “${trimmedName}” already exists.` : null);
  const canSave = isDirty && trimmedName !== "" && !nameError && !errors.description && !isSaving;

  const handleSubmit = form.handleSubmit(async (values) => {
    if (isNameTaken) return;
    setSubmitError(null);

    try {
      const { data: savedFolder } = await saveSkillFolder({
        id: folder?.id,
        name: values.name,
        description: values.description,
        color: values.color,
        isPlatform,
      });
      toast.success(isEditing ? "Folder updated" : `Created folder ${savedFolder.name}`, {
        className: "sonner-toaster-sm",
      });
      onClose();
    } catch (error) {
      setSubmitError(getMutationErrorMessage(error));
    }
  });

  const status = submitError ? (
    <StatusLine tone="error">{submitError}</StatusLine>
  ) : isEditing ? (
    <StatusLine tone={isDirty ? "pending" : "idle"}>
      {isDirty ? "Unsaved changes" : "No changes yet"}
    </StatusLine>
  ) : (
    <StatusLine tone="idle">
      {isPlatform ? "Available in every tenant" : "Shared with everyone in this tenant"}
    </StatusLine>
  );

  return (
    <CardDialog
      isOpen={isOpen}
      onClose={onClose}
      isDismissLocked={isSaving}
      isOutsideClickLocked={isDirty}
      mark={<FolderMark color={color} size="lg" />}
      eyebrow={isEditing ? "Edit folder" : "New folder"}
      title={
        <span className={cn(!trimmedName && "text-muted-foreground")}>
          {trimmedName || (isEditing ? folder?.name : "Untitled folder")}
        </span>
      }
      footer={
        <>
          {status}
          <div className="flex shrink-0 items-center gap-2">
            <CardDialogButton onClick={onClose} disabled={isSaving}>
              Cancel
            </CardDialogButton>
            <CardDialogButton
              type="submit"
              form={formId}
              variant="primary"
              disabled={!canSave}
              isBusy={isSaving}
            >
              {isSaving ? "Saving" : isEditing ? "Save changes" : "Create folder"}
            </CardDialogButton>
          </div>
        </>
      }
    >
      <form id={formId} onSubmit={handleSubmit} noValidate className="space-y-4">
        <FormField
          htmlFor={nameId}
          label="Name"
          length={name.length}
          maxLength={FOLDER_NAME_MAX_LENGTH}
          error={nameError}
        >
          <div className="relative">
            <FolderGlyph
              className={cn(
                "pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 transition-colors",
                trimmedName ? color.glyph : "text-muted-foreground",
              )}
            />
            <input
              id={nameId}
              data-autofocus
              autoComplete="off"
              maxLength={FOLDER_NAME_MAX_LENGTH}
              placeholder="e.g. Finance automations"
              aria-invalid={Boolean(nameError)}
              aria-describedby={nameError ? `${nameId}-error` : undefined}
              {...form.register("name")}
              className={cn(getFieldInputClassName(Boolean(nameError)), "pl-10")}
            />
          </div>
        </FormField>

        <FolderColorPicker selectedColor={color} registration={form.register("color")} />

        <FormField
          htmlFor={descriptionId}
          label="Description"
          isOptional
          length={description.length}
          maxLength={FOLDER_DESCRIPTION_MAX_LENGTH}
          error={errors.description?.message}
        >
          <textarea
            id={descriptionId}
            rows={3}
            maxLength={FOLDER_DESCRIPTION_MAX_LENGTH}
            placeholder="What belongs in this folder?"
            aria-invalid={Boolean(errors.description)}
            {...form.register("description")}
            className={getFieldTextareaClassName(Boolean(errors.description))}
          />
        </FormField>

        <p className="flex gap-2 text-[12px] leading-5 text-muted-foreground">
          <InfoIcon className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
          <span>
            Folders only organize the list. Moving a skill into a folder doesn’t change who can see
            or edit it.
            {isPlatform &&
              " If a tenant already has a folder with this name, its skills move into this platform folder."}
          </span>
        </p>
      </form>
    </CardDialog>
  );
};
