import { useCrudDialogDirty } from "@avplatform/ui/crud-dialog";
import { useCheckAvailability } from "@avplatform/ui/hooks";
import { useUserSessionStore } from "@avplatform/ui/stores";
import { type CrudActionType } from "@avplatform/ui/types";
import { getUserDisplayName } from "@avplatform/ui/utils";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useShallow } from "zustand/react/shallow";

import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

import { isSkillNameAvailable } from "../apis/skill-registry.apis";
import { NO_SKILL_FOLDER_VALUE } from "../constants";
import { skillNameSchema, skillZodSchema } from "../constants/skill-zod-schema.constant";
import { SkillTableDto } from "../dtos/skill-table.dto";
import { ComponentTypeEnum } from "../enums/component-type.enum";
import { useFetchSkillById } from "./useFetchSkillById.hook";
import { useTableTab } from "./useTableTab.hook";

interface UseDefineSkillFormOptions {
  rowId: string;
  crudAction: CrudActionType;
  /** Folder preselected when creating a skill from inside a folder. */
  initialFolderId?: string | null;
}

/**
 * Custom hook for defining a skill form.
 */
export const useDefineSkillForm = ({
  rowId,
  crudAction,
  initialFolderId,
}: UseDefineSkillFormOptions) => {
  // Set skill name state (required for availability check)
  const [skillName, setSkillName] = useState("");

  const { setIsDirty } = useCrudDialogDirty();

  // Get user session
  const { userSession } = useUserSessionStore(
    useShallow((state) => ({
      userSession: state.userSession,
    })),
  );

  // Get query client
  const queryClient = useQueryClient();

  // Define form with zod schema
  const form = useForm<z.infer<typeof skillZodSchema>>({
    resolver: zodResolver(skillZodSchema),
    defaultValues: {
      id: "",
      name: "",
      description: "",
      folderId: initialFolderId ?? NO_SKILL_FOLDER_VALUE,
      isDisabled: false,
      isTenantWideAccess: false,
      createdBy: getUserDisplayName(userSession),
      createdOn: new Date(),
      lastModifiedBy: getUserDisplayName(userSession),
      lastModifiedOn: new Date(),
    },
  });

  // Destructor form values and methods
  const {
    formState: { isDirty },
  } = form;

  // Use this in place DATA_QUERY_KEY to handle Personal/Shared tabs list
  const { queryKey, scope } = useTableTab();

  // The details page can be opened directly, so the list cache may be empty;
  // fall back to the single-skill query used by the details header.
  const { data: detailResponse } = useFetchSkillById(crudAction === "update" ? rowId : "");
  const detailSkill = detailResponse?.data;

  // Fetch skill data when rowId changes
  useEffect(() => {
    // Get skill data from the merged Personal/Shared list in the cache, or from the details query.
    const skillDataList = queryClient.getQueryData<{
      data: SkillTableDto[];
    }>(queryKey);
    const listSkill = skillDataList?.data?.find((item) => item.id === rowId);
    const skillData = listSkill ?? (detailSkill?.id === rowId ? detailSkill : undefined);

    // Set skill name
    setSkillName(skillData?.name ?? "");

    // Set skill data to form
    form.reset({
      id: rowId,
      name: skillData?.name ?? "",
      description: skillData?.description ?? "",
      folderId:
        crudAction === "create"
          ? (initialFolderId ?? NO_SKILL_FOLDER_VALUE)
          : (skillData?.folderId ?? NO_SKILL_FOLDER_VALUE),
      isDisabled: skillData?.isDisabled ?? false,
      isTenantWideAccess: skillData?.isTenantWideAccess ?? false,
      createdBy: skillData?.createdBy ?? getUserDisplayName(userSession),
      createdOn: skillData?.createdOn ? new Date(skillData?.createdOn) : new Date(),
      lastModifiedBy: skillData?.lastModifiedBy ?? getUserDisplayName(userSession),
      lastModifiedOn: skillData?.lastModifiedOn ? new Date(skillData?.lastModifiedOn) : new Date(),
    });
  }, [rowId, form, queryClient, userSession, queryKey, detailSkill, crudAction, initialFolderId]);

  // Get check availability state and methods
  const {
    isAvailable,
    isCheckPending,
    handleInputChange,
    availabilityMessage,
    setAvailabilityMessage,
  } = useCheckAvailability<z.infer<typeof skillZodSchema>, z.ZodString>({
    defaultInputValue: skillName,
    fieldName: "name",
    form,
    fieldSchema: skillNameSchema,
    checkAvailabilityAPIFn: isSkillNameAvailable,
  });

  // Refine form data based on crud action
  const refineFormData = (formData: z.infer<typeof skillZodSchema>) => {
    // Creation scope decides the layer: the space scope creates personal custom
    // skills, the tenant scope creates tenant library skills, and the platform
    // scope creates global library skills. Reachability is scope-based, so the
    // payload carries no role branches.
    const isLibraryCreate = crudAction === "create" && scope !== "space";
    if (crudAction !== "create") {
      const skillDataList = queryClient.getQueryData<{ data: SkillTableDto[] }>(queryKey);
      const listSkill = skillDataList?.data?.find((item) => item.id === (formData.id || rowId));
      const existing = listSkill ?? (detailSkill?.id === rowId ? detailSkill : undefined);
      return {
        id: formData.id || undefined,
        name: formData.name,
        description: formData.description,
        folderId: existing?.folderId ?? null,
        type: existing?.type ?? ComponentTypeEnum.Custom,
        isDisabled: formData.isDisabled,
        createdBy: formData.createdBy,
        createdOn: formData.createdOn?.toISOString(),
        lastModifiedBy: formData.lastModifiedBy,
        lastModifiedOn: formData.lastModifiedOn?.toISOString(),
        accessLevel: existing?.accessLevel ?? ResourceAccessTypeEnum.Personal,
        isTenantWideAccess: existing?.isTenantWideAccess ?? false,
        isGlobal: existing?.isGlobal ?? false,
        isActive: existing?.isActive ?? true,
        fileCount: existing?.fileCount ?? 0,
      };
    }
    return {
      id: formData.id || undefined,
      name: formData.name,
      description: formData.description,
      folderId:
        formData.folderId && formData.folderId !== NO_SKILL_FOLDER_VALUE ? formData.folderId : null,
      type: isLibraryCreate ? ComponentTypeEnum.Platform : ComponentTypeEnum.Custom,
      isDisabled: formData.isDisabled,
      createdBy: formData.createdBy,
      createdOn: formData.createdOn?.toISOString(),
      lastModifiedBy: formData.lastModifiedBy,
      lastModifiedOn: formData.lastModifiedOn?.toISOString(),
      accessLevel: ResourceAccessTypeEnum.Personal,
      isTenantWideAccess: formData.isTenantWideAccess ?? false,
      isGlobal: isLibraryCreate && scope === "platform",
      isActive: true,
      fileCount: 0,
    };
  };

  // Save the form dirty state
  useEffect(() => {
    setIsDirty(isDirty);
  }, [isDirty, setIsDirty]);

  // Reset availability message when dialog closes
  useEffect(() => {
    return () => {
      setAvailabilityMessage(null);
    };
  }, [setAvailabilityMessage]);

  // Return form and methods
  return {
    form,
    isDirty,
    crudAction,
    refineFormData,
    isAvailable,
    availabilityMessage,
    setAvailabilityMessage,
    isCheckPending,
    handleInputChange,
  };
};
