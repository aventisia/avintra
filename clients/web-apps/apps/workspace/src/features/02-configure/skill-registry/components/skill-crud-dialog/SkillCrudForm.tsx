import { SubmitButton } from "@avplatform/ui/buttons";
import { CrudDialogActions, useCrudDialogDirty } from "@avplatform/ui/crud-dialog";
import { Form, InputField, SelectField, SwitchField, TextareaField } from "@avplatform/ui/form";
import { useListOptimisticMutation } from "@avplatform/ui/hooks";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { z } from "zod";

import { skillOptimisticMutationFn } from "../../apis/skill-registry.apis";
import {
  descriptionProps,
  isDisabledProps,
  isTenantWideAccessProps,
  nameProps,
} from "../../constants/skill-form-field-props.constant";
import { skillZodSchema } from "../../constants/skill-zod-schema.constant";
import { SkillTableDto } from "../../dtos/skill-table.dto";
import { useDefineSkillForm } from "../../hooks/useDefineSkillForm.hook";
import { useSkillFolderOptions } from "../../hooks/useSkillFolderOptions.hook";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { getSkillFoldersQueryKey, invalidateSkillQueries } from "../../utils/skill-query.util";

interface SkillCrudFormProps {
  rowId: string;
  crudAction: "create" | "update";
  initialFolderId?: string | null;
}

export const SkillCrudForm = ({ rowId, crudAction, initialFolderId }: SkillCrudFormProps) => {
  const { onCloseConfirmed } = useCrudDialogDirty();
  const queryClient = useQueryClient();

  // Define skill form
  const {
    form,
    isDirty,
    isAvailable,
    availabilityMessage,
    setAvailabilityMessage,
    isCheckPending,
    handleInputChange,
    refineFormData,
  } = useDefineSkillForm({ rowId, crudAction, initialFolderId });

  // Use this in place DATA_QUERY_KEY to handle Personal/Shared tabs list
  const { queryKey, scope } = useTableTab();
  const folderOptions = useSkillFolderOptions();

  // Define optimistic mutation to create or update the skill
  const {
    mutate: mutateSkill,
    isPending,
    isSuccess,
  } = useListOptimisticMutation<SkillTableDto, SkillTableDto | boolean, SkillTableDto>(
    [rowId],
    skillOptimisticMutationFn,
    queryKey,
  );

  // Define submit handler
  const onSubmit = (formData: z.infer<typeof skillZodSchema>) => {
    // Create or update the skill
    mutateSkill({
      payload: refineFormData(formData) as unknown as SkillTableDto,
      crudAction: crudAction,
    });

    // Reset the availability message
    setAvailabilityMessage(null);
  };

  // Refresh detail views after an update and close the dialog once the mutation succeeds
  useEffect(() => {
    if (!isSuccess) return;
    if (crudAction === "update") {
      invalidateSkillQueries(queryClient, rowId);
    } else {
      void queryClient.invalidateQueries({ queryKey: getSkillFoldersQueryKey() });
    }
    onCloseConfirmed();
  }, [isSuccess, crudAction, onCloseConfirmed, queryClient, rowId]);

  return (
    <Form methods={form} onSubmit={form.handleSubmit(onSubmit)}>
      <InputField
        {...nameProps}
        onChangeCapture={(e) => handleInputChange(e.currentTarget.value)}
        nonErrorMessage={availabilityMessage}
        disabled={crudAction !== "create"}
      />
      <TextareaField {...descriptionProps} />
      {crudAction === "create" && (
        <SelectField
          name="folderId"
          label="Folder"
          selectOptions={folderOptions}
          placeholder="No folder"
          description="Optional. Folders only organize the list."
        />
      )}
      {crudAction === "create" && scope === "space" && <SwitchField {...isTenantWideAccessProps} />}
      {crudAction !== "create" && <SwitchField {...isDisabledProps} />}
      <CrudDialogActions>
        <SubmitButton
          primaryText={crudAction === "create" ? "Create skill" : "Save changes"}
          secondaryText={crudAction === "create" ? "Creating..." : "Saving..."}
          isPending={isPending}
          disabled={!isDirty || !isAvailable || isCheckPending}
        />
      </CrudDialogActions>
    </Form>
  );
};
