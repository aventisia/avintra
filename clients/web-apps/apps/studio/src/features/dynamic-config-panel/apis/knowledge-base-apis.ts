import { IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";
import { ISelectOption } from "@avplatform/ui/types";

import { getStudioSpaceHeaders } from "@/utils/space-headers";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/knowledge-base`;

/**
 * Retrieves knowledge base options for multi-select controls, limited to those the given
 * agent (flow) may use when a flow id is passed.
 */
export const getKnowledgeBaseSelectOptions = (flowId?: string) => {
  return axiosInstance
    .get<IHttpResponse<ISelectOption[]>>(`${baseAPIURL}/kb-to-select`, {
      headers: getStudioSpaceHeaders(),
      params: flowId ? { flowId } : undefined,
    })
    .then((res) => res.data);
};
