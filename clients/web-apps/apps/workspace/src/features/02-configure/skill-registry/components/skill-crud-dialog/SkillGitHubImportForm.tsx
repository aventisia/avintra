import { SubmitButton } from "@avplatform/ui/buttons";
import { CrudDialogActions, useCrudDialogDirty } from "@avplatform/ui/crud-dialog";
import { Form, InputField, TextareaField } from "@avplatform/ui/form";
import { useCheckAvailability } from "@avplatform/ui/hooks";
import { toast } from "@avplatform/ui/sonner";
import type { CustomFormMessage } from "@avplatform/ui/types";
import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router-dom";
import { z } from "zod";

import { isSkillNameAvailable } from "../../apis/skill-registry.apis";
import { SKILL_SCOPE_BASE_PATHS } from "../../constants";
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

export const SkillGitHubImportForm = () => {
  const { onCloseConfirmed, setIsDirty } = useCrudDialogDirty();
  const navigate = useNavigate();
  const scope = useSkillScope();

  const form = useForm<z.infer<typeof skillGitHubImportZodSchema>>({
    resolver: zodResolver(skillGitHubImportZodSchema),
    defaultValues: {
      name: "",
      description: "",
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
            const message =
              (previewError as { response?: { data?: { message?: string } } })?.response?.data
                ?.message ||
              (previewError as Error).message ||
              "Could not preview this GitHub URL";
            setPreviewMessage({ type: "Red", message });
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
      const message =
        (error as { response?: { data?: { message?: string } } })?.response?.data?.message ||
        (error as Error).message ||
        "Failed to import skill from GitHub";
      toast.error(message);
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
