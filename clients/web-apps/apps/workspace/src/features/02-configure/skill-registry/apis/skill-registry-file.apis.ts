import { IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getConfigHeaders as getSpaceHeaders } from "@/utils/space-headers";

import { RenameSkillFileDto } from "../dtos/rename-skill-file.dto";
import { RenameSkillFolderDto } from "../dtos/rename-skill-folder.dto";
import { SkillFileDto } from "../dtos/skill-file.dto";
import { UpdateSkillFileRunnableDto } from "../dtos/update-skill-file-runnable.dto";
import { UpdateSkillFileDto } from "../dtos/update-skill-file.dto";

export const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/skill-registry`;

interface RegisterSkillFileDto {
  fileName: string;
  content: string;
  fileType?: string;
}

/**
 * Retrieves all files registered under a specific skill.
 */
export const getSkillFiles = (skillId: string) => {
  return axiosInstance
    .get<IHttpResponse<SkillFileDto[]>>(`${baseAPIURL}/${skillId}/files`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves a single skill file, including its content, by its ID.
 */
export const getSkillFile = (skillId: string, fileId: string) => {
  return axiosInstance
    .get<IHttpResponse<SkillFileDto>>(`${baseAPIURL}/${skillId}/files/${fileId}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Registers a file under a specific skill.
 */
export const registerSkillFile = (skillId: string, dto: RegisterSkillFileDto) => {
  return axiosInstance
    .post<IHttpResponse<SkillFileDto>>(`${baseAPIURL}/${skillId}/files`, dto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Updates the text content of a skill file.
 */
export const updateSkillFile = (skillId: string, fileId: string, dto: UpdateSkillFileDto) => {
  return axiosInstance
    .put<IHttpResponse<SkillFileDto>>(`${baseAPIURL}/${skillId}/files/${fileId}`, dto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Renames a skill file path while preserving its content and settings.
 */
export const renameSkillFile = (skillId: string, fileId: string, dto: RenameSkillFileDto) => {
  return axiosInstance
    .put<IHttpResponse<SkillFileDto>>(`${baseAPIURL}/${skillId}/files/${fileId}/rename`, dto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Renames a skill folder path, moving every file under it.
 */
export const renameSkillFolder = (skillId: string, dto: RenameSkillFolderDto) => {
  return axiosInstance
    .put<IHttpResponse<SkillFileDto[]>>(`${baseAPIURL}/${skillId}/folders/rename`, dto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Marks a skill file runnable or not, with the packages and timeout it needs.
 */
export const updateSkillFileRunnable = (
  skillId: string,
  fileId: string,
  dto: UpdateSkillFileRunnableDto,
) => {
  return axiosInstance
    .put<IHttpResponse<SkillFileDto>>(`${baseAPIURL}/${skillId}/files/${fileId}/runnable`, dto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Deletes a file from a skill.
 */
export const deleteSkillFile = (skillId: string, fileId: string) => {
  return axiosInstance
    .delete<IHttpResponse<boolean>>(`${baseAPIURL}/${skillId}/files/${fileId}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Downloads all skill files as a zip archive.
 */
export const downloadSkillZip = (skillId: string) => {
  return axiosInstance
    .get(`${baseAPIURL}/${skillId}/files/download`, {
      responseType: "blob",
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

export type { RegisterSkillFileDto };
