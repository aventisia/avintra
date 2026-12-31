import { SubmitButton } from "@avplatform/ui/buttons";
import { CrudDialogActions, useCrudDialogDirty } from "@avplatform/ui/crud-dialog";
import { Form, InputField, SelectField, TextareaField } from "@avplatform/ui/form";
import { useCheckAvailability } from "@avplatform/ui/hooks";
import { toast } from "@avplatform/ui/sonner";
import type { CustomFormMessage } from "@avplatform/ui/types";
import { getMutationErrorMessage } from "@avplatform/ui/utils";
import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { z } from "zod";

import { isSkillNameAvailable } from "../../apis/skill-registry.apis";
import { NO_SKILL_FOLDER_VALUE, SKILL_SCOPE_BASE_PATHS } from "../../constants";
import {
  descriptionProps,
  githubUrlProps,
  nameProps,
} from "../../constants/skill-form-field-props.constant";
import {
  githubUrlSchema,
  skillGitHubImportZodSchema,
  skillNameSchema,
} from "../../constants/skill-zod-schema.constant";
import { useSkillScope } from "../../contexts/skill-scope.context";
import { ComponentTypeEnum } from "../../enums/component-type.enum";
import { useImportSkillFromGitHub } from "../../hooks/useImportSkillFromGitHub.hook";
import { usePreviewSkillFromGitHub } from "../../hooks/usePreviewSkillFromGitHub.hook";
import { useSkillFolderOptions } from "../../hooks/useSkillFolderOptions.hook";

export const SkillGitHubImportForm = ({ initialFolderId }: { initialFolderId?: string | null }) => {
  const { onCloseConfirmed, setIsDirty } = useCrudDialogDirty();
  const navigate = useNavigate();
  const scope = useSkillScope();
  const folderOptions = useSkillFolderOptions();

  const form = useForm<z.infer<typeof skillGitHubImportZodSchema>>({
    resolver: zodResolver(skillGitHubImportZodSchema),
    defaultValues: {
      name: "",
      description: "",
      folderId: initialFolderId ?? NO_SKILL_FOLDER_VALUE,
      githubUrl: "",
    },
  });

  const {
    formState: { isDirty },
  } = form;

  const {
    isAvailable,
    isCheckPending,
    handleInputChange,
    availabilityMessage,
    setAvailabilityMessage,
  } = useCheckAvailability<z.infer<typeof skillGitHubImportZodSchema>, z.ZodString>({
    defaultInputValue: "",
    fieldName: "name",
    form,
    fieldSchema: skillNameSchema,
    checkAvailabilityAPIFn: isSkillNameAvailable,
  });

  const { mutate: importSkill, isPending, isSuccess, data, error } = useImportSkillFromGitHub();
  const { mutate: previewSkill, isPending: isPreviewPending } = usePreviewSkillFromGitHub();
  const [previewMessage, setPreviewMessage] = useState<CustomFormMessage | null>(null);
  const lastPreviewedUrl = useRef("");
  const handleInputChangeRef = useRef(handleInputChange);
  handleInputChangeRef.current = handleInputChange;

  const githubUrl = form.watch("githubUrl");

  useEffect(() => {
    const url = (githubUrl ?? "").trim();
    if (!url) {
      lastPreviewedUrl.current = "";
      setPreviewMessage(null);
      return;
    }
    if (githubUrlSchema.safeParse(url).success === false) {
      setPreviewMessage(null);
      return;
    }
    if (url === lastPreviewedUrl.current) return;

    const handler = setTimeout(() => {
      setPreviewMessage({ type: "Gray", message: "Fetching skill details..." });
      previewSkill(
        { githubUrl: url },
        {
          onSuccess: (res) => {
            lastPreviewedUrl.current = url;
            const suggestedName = res.data?.name ?? "";
            const suggestedDescription = res.data?.description ?? "";
            if (suggestedName) {
              form.setValue("name", suggestedName, { shouldDirty: true, shouldValidate: true });
              handleInputChangeRef.current(suggestedName);
            }
            form.setValue("description", suggestedDescription, {
              shouldDirty: true,
              shouldValidate: true,
            });
            const fileCount = res.data?.fileCount ?? 0;
            setPreviewMessage({
              type: "Green",
              message: `Found ${fileCount} file(s) — name and description filled in`,
            });
          },
          onError: (previewError) => {
            setPreviewMessage({ type: "Red", message: getMutationErrorMessage(previewError) });
          },
        },
      );
    }, 800);
    return () => clearTimeout(handler);
  }, [githubUrl, form, previewSkill]);

  const onSubmit = (formData: z.infer<typeof skillGitHubImportZodSchema>) => {
    setAvailabilityMessage(null);
    const isLibraryImport = scope !== "space";
    importSkill({
      name: formData.name,
      description: formData.description,
      folderId:
        formData.folderId && formData.folderId !== NO_SKILL_FOLDER_VALUE ? formData.folderId : null,
      githubUrl: formData.githubUrl,
      ...(isLibraryImport
        ? { type: ComponentTypeEnum.Platform, isGlobal: scope === "platform" }
        : {}),
    });
  };

  useEffect(() => {
    setIsDirty(isDirty);
  }, [isDirty, setIsDirty]);

  useEffect(() => {
    if (isSuccess && data?.data) {
      if (data.message) toast.success(data.message);
      onCloseConfirmed();
      navigate(`${SKILL_SCOPE_BASE_PATHS[scope]}/${data.data.id}?skill=${data.data.name}`);
    }
  }, [isSuccess, data, onCloseConfirmed, navigate, scope]);

  useEffect(() => {
    if (error) {
      toast.error(getMutationErrorMessage(error));
    }
  }, [error]);

  return (
    <Form methods={form} onSubmit={form.handleSubmit(onSubmit)}>
      <InputField {...githubUrlProps} autoFocus nonErrorMessage={previewMessage} />
      <InputField
        {...nameProps}
        autoFocus={false}
        onChangeCapture={(e) => handleInputChange(e.currentTarget.value)}
        nonErrorMessage={availabilityMessage}
      />
      <TextareaField {...descriptionProps} />
      <SelectField
        name="folderId"
        label="Folder"
        selectOptions={folderOptions}
        placeholder="No folder"
        description="Optional. Folders only organize the list."
      />
      <CrudDialogActions>
        <SubmitButton
          primaryText="Import skill"
          secondaryText="Importing..."
          isPending={isPending}
          disabled={!isDirty || !isAvailable || isCheckPending || isPreviewPending}
        />
      </CrudDialogActions>
    </Form>
  );
};
