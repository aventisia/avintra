import { IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";
import { toast } from "@avplatform/ui/sonner";

import { getStudioSpaceHeaders } from "@/utils/space-headers";

import { PUBLISH_TIMEOUT_MS, PUBLISH_VERIFY_TIMEOUT_MS } from "../constants/publish-flow.constant";
import { FlowSilentUpdateDto } from "../dtos/flow-silent-update-dto";
import { LoadFlowDto } from "../dtos/load-flow-dto";
import { PublishFlowDto } from "../dtos/publish-flow";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/flow`;

/**
 * Gets flow record to load when user opens it in studio
 * @param id Flow record Id (Primary Key)
 * @returns Flow data required for studio to load flow
 */
const getFlowToLoad = (id: string, versionId?: string) => {
  const url = versionId
    ? `${baseAPIURL}/load/${id}?versionId=${versionId}`
    : `${baseAPIURL}/load/${id}`;

  return axiosInstance
    .get<IHttpResponse<LoadFlowDto>>(url, { headers: getStudioSpaceHeaders() })
    .then((res) => res.data)
    .catch(() => {
      toast.error("Unable to load flow. Please try again.");
      return null;
    });
};

/**
 * Reads whether a flow version is published without changing the cached flow.
 * @param id Flow record Id (Primary Key)
 * @param versionId Flow version Id
 * @returns Published state, or null when the check could not be completed
 */
const getFlowPublicationStatus = async (id: string, versionId: string) => {
  const url = `${baseAPIURL}/load/${id}?versionId=${versionId}`;

  try {
    const res = await axiosInstance.get<IHttpResponse<LoadFlowDto>>(url, {
      headers: getStudioSpaceHeaders(),
      timeout: PUBLISH_VERIFY_TIMEOUT_MS,
      ownsErrors: true,
    });
    return res.data.data?.isPublished === true;
  } catch {
    return null;
  }
};

/**
 * Updates flow's nodes, edges etc silently in the background
 * @param putObj Dto containing nodes, edges etc
 * @returns True if update job is successful, else false
 */
const updateFlowSilently = (putObj: FlowSilentUpdateDto) => {
  return axiosInstance
    .put<IHttpResponse<boolean>>(`${baseAPIURL}/save`, putObj, {
      headers: getStudioSpaceHeaders(),
    })
    .then((res) => res.data);
};

const publishFlow = (putObj: PublishFlowDto) => {
  return axiosInstance
    .put<IHttpResponse<boolean>>(`${baseAPIURL}/publish`, putObj, {
      headers: getStudioSpaceHeaders(),
      timeout: PUBLISH_TIMEOUT_MS,
      ownsErrors: true,
    })
    .then((res) => res.data);
};

export { getFlowToLoad, getFlowPublicationStatus, updateFlowSilently, publishFlow };
