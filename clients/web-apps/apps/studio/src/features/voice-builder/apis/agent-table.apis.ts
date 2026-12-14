import { IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { getStudioSpaceHeaders } from "@/utils/space-headers";

import type { AgentTableDto } from "../dtos/agent-table.dto";

/**
 * Retrieves a list of published flow versions in the current space.
 */
export const getPublishFlowVersions = () =>
  axiosInstance
    .get<IHttpResponse<AgentTableDto[]>>(
      `${import.meta.env.VITE_WORKSPACE_API_PATH}/agent/published`,
      { headers: getStudioSpaceHeaders() },
    )
    .then((res) => res.data.data ?? []);
