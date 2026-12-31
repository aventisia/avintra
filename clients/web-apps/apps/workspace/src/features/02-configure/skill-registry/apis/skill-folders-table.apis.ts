import { IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getSpaceHeaders } from "@/utils/space-headers";

import { InsertSkillFolderDto } from "../dtos/insert-skill-folder.dto";
import { SkillFolderDto } from "../dtos/skill-folder.dto";
import { UpdateSkillFolderDto } from "../dtos/update-skill-folder.dto";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/skill-folder`;

/**
 * Retrieves the platform folders and the current tenant's folders.
 */
export const getSkillFolders = () => {
  return axiosInstance
    .get<IHttpResponse<SkillFolderDto[]>>(`${baseAPIURL}/list`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Inserts a new folder for the current tenant.
 */
export const createSkillFolder = (insertSkillFolderDto: InsertSkillFolderDto) => {
  return axiosInstance
    .post<IHttpResponse<SkillFolderDto>>(`${baseAPIURL}`, insertSkillFolderDto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Inserts a new platform-wide folder and merges any tenant folders with the same name into it.
 */
export const createPlatformSkillFolder = (insertSkillFolderDto: InsertSkillFolderDto) => {
  return axiosInstance
    .post<IHttpResponse<SkillFolderDto>>(`${baseAPIURL}/platform`, insertSkillFolderDto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Updates an existing folder of the current tenant.
 */
export const updateSkillFolder = (updateSkillFolderDto: UpdateSkillFolderDto) => {
  return axiosInstance
    .put<IHttpResponse<SkillFolderDto>>(`${baseAPIURL}`, updateSkillFolderDto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Updates an existing platform-wide folder and merges any tenant folders with the same name into it.
 */
export const updatePlatformSkillFolder = (updateSkillFolderDto: UpdateSkillFolderDto) => {
  return axiosInstance
    .put<IHttpResponse<SkillFolderDto>>(`${baseAPIURL}/platform`, updateSkillFolderDto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Deletes an existing folder of the current tenant and unfiles its skills.
 */
export const deleteSkillFolder = (folderId: string) => {
  return axiosInstance
    .delete<IHttpResponse<boolean>>(`${baseAPIURL}/${folderId}`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Deletes an existing platform-wide folder and unfiles its skills.
 */
export const deletePlatformSkillFolder = (folderId: string) => {
  return axiosInstance
    .delete<IHttpResponse<boolean>>(`${baseAPIURL}/platform/${folderId}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};
