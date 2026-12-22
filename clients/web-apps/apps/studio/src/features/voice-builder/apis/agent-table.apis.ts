import { IHttpResponse } from "@avplatform/ui/dtos";
import { axiosInstance } from "@avplatform/ui/lib";

import { getStudioSpaceHeaders } from "@/utils/space-headers";

import type { AgentTableDto } from "../dtos/agent-table.dto";

/**
 * Retrieves flow versions in the current space, optionally including accessible unpublished
 * Voice agents.
 */
export const getPublishFlowVersions = (includeUnpublished = false) =>
  axiosInstance
    .get<IHttpResponse<AgentTableDto[]>>(
      `${import.meta.env.VITE_WORKSPACE_API_PATH}/agent/published${
        includeUnpublished ? "?includeUnpublished=true" : ""
      }`,
      { headers: getStudioSpaceHeaders() },
    )
    .then((res) => res.data.data ?? []);
