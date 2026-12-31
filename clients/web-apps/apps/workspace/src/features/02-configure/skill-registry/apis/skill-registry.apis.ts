import {
  CheckAvailabilityDto,
  IHttpResponse,
  IOptimisticMutation,
  TrueFalseResultDto,
} from "@avplatform/ui/dtos";
import { type ISelectOption } from "@avplatform/ui/types";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getConfigHeaders as getSpaceHeaders } from "@/utils/space-headers";

import { ImportSkillFromGitHubDto } from "../dtos/import-skill-from-github.dto";
import { MoveSkillToFolderDto } from "../dtos/move-skill-to-folder.dto";
import { PreviewSkillFromGitHubDto } from "../dtos/preview-skill-from-github.dto";
import { SkillGitHubPreviewDto } from "../dtos/skill-github-preview.dto";
import { SkillTableDto } from "../dtos/skill-table.dto";

export const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/skill-registry`;

/**
 * Retrieves list of skills (personal and shared with the current user).
 */
export const getSkills = () => {
  return axiosInstance
    .get<IHttpResponse<SkillTableDto[]>>(`${baseAPIURL}/list`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Checks the availability of a skill name.
 */
export const isSkillNameAvailable = (postObj: CheckAvailabilityDto) => {
  return axiosInstance
    .post<IHttpResponse<TrueFalseResultDto>>(`${baseAPIURL}/is-available`, postObj, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves a skill by its ID.
 */
export const getSkillById = (skillId: string) => {
  return axiosInstance
    .get<IHttpResponse<SkillTableDto>>(`${baseAPIURL}/${skillId}`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Inserts a new skill.
 */
export const insertSkill = (newSkill: SkillTableDto) => {
  return axiosInstance
    .post<IHttpResponse<SkillTableDto>>(`${baseAPIURL}`, newSkill, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Imports a skill with files from a public GitHub location.
 */
export const importSkillFromGitHub = (importDto: ImportSkillFromGitHubDto) => {
  return axiosInstance
    .post<IHttpResponse<SkillTableDto>>(`${baseAPIURL}/import-from-github`, importDto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Previews a skill from a public GitHub location without creating it.
 */
export const previewSkillFromGitHub = (previewDto: PreviewSkillFromGitHubDto) => {
  return axiosInstance
    .post<IHttpResponse<SkillGitHubPreviewDto>>(`${baseAPIURL}/preview-from-github`, previewDto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Updates an existing skill.
 */
export const updateSkill = (updatedSkill: SkillTableDto) => {
  return axiosInstance
    .put<IHttpResponse<SkillTableDto>>(`${baseAPIURL}`, updatedSkill, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Moves a skill into a folder or back to the unfiled list.
 */
export const moveSkillToFolder = (moveSkillToFolderDto: MoveSkillToFolderDto) => {
  return axiosInstance
    .put<IHttpResponse<boolean>>(`${baseAPIURL}/folder`, moveSkillToFolderDto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Deletes a skill by its ID.
 */
export const deleteSkill = (id: string) => {
  return axiosInstance
    .delete<IHttpResponse<boolean>>(`${baseAPIURL}/${id}`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Deletes multiple skills by their IDs.
 */
export const deleteSkills = (ids: string[]) => {
  return axiosInstance
    .post<IHttpResponse<boolean>>(`${baseAPIURL}/delete-multiple`, ids, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves the platform default skills available to the current tenant. Disabled
 * skills are returned only when an admin curating the library asks for them.
 */
export const getPlatformSkills = (includeDisabled = false) => {
  return axiosInstance
    .get<IHttpResponse<SkillTableDto[]>>(`${baseAPIURL}/platform`, {
      headers: getSpaceHeaders(),
      params: { includeDisabled },
    })
    .then((res) => res.data);
};

/**
 * Retrieves skills accessible to the current user in selectable option format.
 */
export const getSelectableSkillOptions = () => {
  return axiosInstance
    .get<IHttpResponse<ISelectOption[]>>(`${baseAPIURL}/skills-to-select`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Enables or disables a library skill for the current tenant.
 */
export const setSkillEnabledState = (id: string, isEnabled: boolean) => {
  return axiosInstance
    .post<IHttpResponse<SkillTableDto>>(
      `${baseAPIURL}/${id}/enabled-state`,
      { isEnabled },
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Enables or disables a global library skill platform-wide.
 */
export const setSkillGlobalState = (id: string, isEnabled: boolean) => {
  return axiosInstance
    .post<IHttpResponse<SkillTableDto>>(
      `${baseAPIURL}/${id}/global-state`,
      { isEnabled },
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Performs an optimistic mutation on a skill based on the provided CRUD action.
 *
 * @param {IOptimisticMutation<SkillTableDto | string | string[]>} options - The options for the optimistic mutation.
 * @returns {Promise<unknown>} - A promise that resolves to the result of the mutation.
 * @throws {Error} - If an invalid action type is provided.
 */
export const skillOptimisticMutationFn = ({
  payload,
  crudAction,
}: IOptimisticMutation<SkillTableDto | string | string[]>) => {
  switch (crudAction) {
    case "create":
      return insertSkill(payload as SkillTableDto);
    case "update":
      return updateSkill(payload as SkillTableDto);
    case "delete":
      return deleteSkill(payload as string);
    case "delete-multiple":
      return deleteSkills(payload as string[]);
    default:
      throw new Error("Invalid action type");
  }
};
