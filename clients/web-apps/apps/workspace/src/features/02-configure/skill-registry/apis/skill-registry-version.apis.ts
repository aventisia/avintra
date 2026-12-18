import { IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getConfigHeaders as getSpaceHeaders } from "@/utils/space-headers";

import { SkillVersionDetailDto, SkillVersionDto } from "../dtos/skill-version.dto";

export const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/skill-registry`;

/**
 * Retrieves the metadata list of versions for a skill, newest first.
 */
export const getSkillVersions = (skillId: string) => {
  return axiosInstance
    .get<IHttpResponse<SkillVersionDto[]>>(`${baseAPIURL}/${skillId}/versions`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves one skill version including its captured metadata and files.
 */
export const getSkillVersion = (skillId: string, versionId: string) => {
  return axiosInstance
    .get<IHttpResponse<SkillVersionDetailDto>>(`${baseAPIURL}/${skillId}/versions/${versionId}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Makes a version the current version and restores the live skill and files to its snapshot.
 */
export const makeSkillVersionCurrent = (skillId: string, versionId: string) => {
  return axiosInstance
    .post<IHttpResponse<SkillVersionDetailDto>>(
      `${baseAPIURL}/${skillId}/versions/${versionId}/make-current`,
      undefined,
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};
