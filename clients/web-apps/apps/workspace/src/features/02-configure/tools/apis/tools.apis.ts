import { IHttpResponse, IOptimisticMutation, TrueFalseResultDto } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getConfigHeaders as getSpaceHeaders } from "@/utils/space-headers";

import {
  AddConnectorDto,
  ConnectConnectorDto,
  ConnectorActionDto,
  ConnectorConnectionDto,
  ConnectorToolDto,
} from "../dtos/connector-tool.dto";
import { TestToolDto, TestToolResponseDto, ToolAvailabilityDto, ToolDto } from "../dtos/index";
import { stripClientOnlyOperationFields } from "../utils/manual-openapi.util";

export const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/tools`;

/**
 * Retrieves list of tools based on ownership scope.
 */
export const getPersonalTools = () => {
  return axiosInstance
    .get<IHttpResponse<ToolDto[]>>(`${baseAPIURL}/list`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};
/**
 * Retrieves all shared tools.
 */
export const getSharedTools = () => {
  return axiosInstance
    .get<IHttpResponse<ToolDto[]>>(`${baseAPIURL}/list/shared`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Checks whether a tool name is available.
 */
export const isToolNameAvailable = (postObj: ToolAvailabilityDto) => {
  return axiosInstance
    .post<IHttpResponse<TrueFalseResultDto>>(`${baseAPIURL}/is-available`, postObj, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves a single tool by its identifier.
 */
export const getToolById = (id: string) => {
  return axiosInstance
    .get<IHttpResponse<ToolDto>>(`${baseAPIURL}/${id}`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Retrieves a tool by its name within the current environment.
 */
export const getToolByName = (toolName: string) => {
  return axiosInstance
    .get<IHttpResponse<ToolDto>>(`${baseAPIURL}/by-name/${encodeURIComponent(toolName)}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Creates a new tool.
 */
export const createTool = (newTool: ToolDto) => {
  return axiosInstance
    .post<IHttpResponse<ToolDto>>(
      `${baseAPIURL}`,
      { ...newTool, manualOperations: stripClientOnlyOperationFields(newTool.manualOperations) },
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Updates an existing tool.
 */
export const updateTool = (updatedTool: ToolDto) => {
  return axiosInstance
    .put<IHttpResponse<ToolDto>>(
      `${baseAPIURL}`,
      {
        ...updatedTool,
        manualOperations: stripClientOnlyOperationFields(updatedTool.manualOperations),
      },
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Deletes a tool by its identifier.
 */
export const deleteTool = (id: string) => {
  return axiosInstance
    .delete<IHttpResponse<boolean>>(`${baseAPIURL}/${id}`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Deletes multiple tools by their identifiers.
 */
export const deleteMultipleTools = (ids: string[]) => {
  return axiosInstance
    .post<IHttpResponse<number>>(`${baseAPIURL}/delete-multiple`, ids, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Tests a tool operation in the playground.
 */
export const testTool = (id: string, dto: TestToolDto) => {
  return axiosInstance
    .post<IHttpResponse<TestToolResponseDto>>(`${baseAPIURL}/${id}/test`, dto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Tests a tool operation by calling the LLM pipeline API directly.
 * IMPORTANT NOTE: this targets the LLM-pipeline test contract, not the Workspace ServiceResponse<T> envelope.
 */
export const testToolDirectly = (dto: TestToolDto & { baseUrl: string; openApiSpec?: string }) => {
  const llmPipelineBaseUrl = import.meta.env.VITE_LLMPIPELINE_API_PATH;
  return axiosInstance
    .post<TestToolResponseDto>(`${llmPipelineBaseUrl}/custom-tools/test`, dto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Sets the active state of a tool.
 */
export const setToolActiveState = (id: string, isActive: boolean) => {
  return axiosInstance
    .post<IHttpResponse<ToolDto>>(
      `${baseAPIURL}/${id}/active-state`,
      { isActive },
      {
        headers: getSpaceHeaders(),
      },
    )
    .then((res) => res.data);
};

/**
 * Enables or disables a library tool for the current tenant.
 */
export const setToolEnabledState = (id: string, isEnabled: boolean) => {
  return axiosInstance
    .post<IHttpResponse<ToolDto>>(
      `${baseAPIURL}/${id}/enabled-state`,
      { isEnabled },
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Retrieves all platform's default tools.
 */
export const getPlatformTools = () => {
  return axiosInstance
    .get<IHttpResponse<ToolDto[]>>(`${baseAPIURL}/platform`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Retrieves every library tool with its platform-wide on/off state, for the super admin.
 */
export const getGlobalPlatformTools = () => {
  return axiosInstance
    .get<IHttpResponse<ToolDto[]>>(`${baseAPIURL}/platform/global`, { headers: getSpaceHeaders() })
    .then((res) => res.data);
};

/**
 * Enables or disables a library tool for every tenant.
 */
export const setToolGlobalState = (id: string, isEnabled: boolean) => {
  return axiosInstance
    .post<IHttpResponse<ToolDto>>(
      `${baseAPIURL}/${id}/global-state`,
      { isEnabled },
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Retrieves the tools the current user can add to their connector catalog.
 */
export const getConnectors = (addedOnly = false) => {
  return axiosInstance
    .get<IHttpResponse<ConnectorToolDto[]>>(`${baseAPIURL}/my-connectors`, {
      params: { addedOnly },
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Adds a tool to the current user's connector catalog.
 */
export const addConnector = (payload: AddConnectorDto) => {
  return axiosInstance
    .post<IHttpResponse<ConnectorToolDto>>(`${baseAPIURL}/my-connectors`, payload, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Adds or reconnects a personal connector through the server-owned connection flow.
 */
export const connectConnector = (payload: ConnectConnectorDto) => {
  return axiosInstance
    .post<IHttpResponse<ConnectorConnectionDto>>(`${baseAPIURL}/my-connectors/connect`, payload, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves and finalizes a personal connector's current connection state.
 */
export const getConnectorConnection = (userToolId: string) => {
  return axiosInstance
    .get<IHttpResponse<ConnectorConnectionDto>>(
      `${baseAPIURL}/my-connectors/${userToolId}/connection`,
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Disconnects a personal connector and removes its personal credential.
 */
export const disconnectConnector = (userToolId: string) => {
  return axiosInstance
    .delete<IHttpResponse<boolean>>(`${baseAPIURL}/my-connectors/${userToolId}/connection`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Removes a tool from the current user's connector catalog.
 */
export const removeConnector = (userToolId: string) => {
  return axiosInstance
    .delete<IHttpResponse<boolean>>(`${baseAPIURL}/my-connectors/${userToolId}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Updates the actions and approval modes of a connector.
 */
export const updateConnectorActions = (userToolId: string, actions: ConnectorActionDto[]) => {
  return axiosInstance
    .put<IHttpResponse<ConnectorToolDto>>(
      `${baseAPIURL}/my-connectors/${userToolId}/actions`,
      { actions },
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Performs an optimistic mutation on a tool based on the provided CRUD action.
 */
export const toolOptimisticMutationFn = ({
  payload,
  crudAction,
}: IOptimisticMutation<ToolDto | string | string[]>) => {
  switch (crudAction) {
    case "create":
      return createTool(payload as ToolDto);
    case "update":
      return updateTool(payload as ToolDto);
    case "delete":
      return deleteTool(payload as string);
    case "delete-multiple":
      return deleteMultipleTools(payload as string[]);
    default:
      throw new Error("Invalid action type");
  }
};
