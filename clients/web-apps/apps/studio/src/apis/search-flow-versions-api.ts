import { IHttpResponse } from "@avplatform/ui/dtos";
import { FlowTypesEnum } from "@avplatform/ui/enums";
import { axiosInstance } from "@avplatform/ui/lib";

import { getStudioSpaceHeaders } from "@/utils/space-headers";

import { SearchFlowVersionResDto } from "../dtos/search-flow-version-res-dto";

// Base API URL from environment variables
const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}`;

const getSearchHeaders = (spaceId?: string | null): Record<string, string> =>
  spaceId === undefined ? getStudioSpaceHeaders() : spaceId ? { "X-Space-Id": spaceId } : {};

/**
 * Fetch a list of flow versions based on search criteria, including an optional search keyword, flow type, and a flag to include only published versions.
 *
 * @param query - Optional search keyword to filter flow versions.
 * @param type - Optional flow type to filter results (default: Agent).
 * @param includePublishedOnly - Whether to include only published flow versions (default: true).
 * @param headers - Request headers, including the space scope.
 * @returns A promise that resolves to a list of matching flow versions wrapped in an HTTP response object.
 */
const searchFlowVersions = (
  query: string = "",
  type: string = "Agent",
  includePublishedOnly: boolean = true,
  headers: Record<string, string> = getStudioSpaceHeaders(),
) => {
  return axiosInstance
    .get<IHttpResponse<SearchFlowVersionResDto[]>>(
      `${baseAPIURL}/flow-version/search?query=${encodeURIComponent(query)}&type=${type}&includePublishedOnly=${includePublishedOnly}`,
      { headers },
    )
    .then((res) => res.data);
};

/**
 * Fetch published agent flow versions for the flow selector.
 *
 * @param query - Optional search keyword to filter flow versions.
 * @param spaceId - Space to scope the search to; omit to use the loaded flow's space.
 * @returns A promise that resolves to the matching published agent flow versions.
 */
const searchAgentFlowVersions = (query: string = "", spaceId?: string | null) => {
  return searchFlowVersions(query, FlowTypesEnum.Agent, true, getSearchHeaders(spaceId)).then(
    (response) => response.data ?? [],
  );
};

/**
 * Fetch a flow version by its id.
 *
 * @param flowVersionId - Id of the flow version to retrieve.
 * @returns A promise that resolves to the matching flow version wrapped in an HTTP response object.
 */
const getFlowVersion = (flowVersionId: string) => {
  return axiosInstance
    .get<IHttpResponse<SearchFlowVersionResDto>>(`${baseAPIURL}/flow-version/${flowVersionId}`, {
      headers: getStudioSpaceHeaders(),
    })
    .then((res) => res.data);
};

export { getFlowVersion, searchAgentFlowVersions, searchFlowVersions };
