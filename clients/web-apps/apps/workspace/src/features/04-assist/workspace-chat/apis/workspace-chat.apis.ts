import { IHttpResponse } from "@avplatform/ui/dtos";
import { type AxiosRequestConfig } from "axios";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getSpaceHeaders } from "@/utils/space-headers";

import { ChatArtifactSlidesDto } from "../dtos/chat-artifact-slides.dto";
import { ChatArtifactDto } from "../dtos/chat-artifact.dto";
import { ConversationDto } from "../dtos/conversation.dto";
import { GenerateFromSpecDto } from "../dtos/generate-from-spec.dto";
import { InsertChatArtifactDto } from "../dtos/insert-chat-artifact.dto";
import { UpdateChatArtifactDto } from "../dtos/update-chat-artifact.dto";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/conversations`;
const artifactAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/assist/chat-artifacts`;
const SLIDE_TIMEOUT_MS = 120_000;

/**
 * Retrieves active agent-less landing conversations for the current user.
 */
export const getLandingActiveConversations = () => {
  return axiosInstance
    .get<IHttpResponse<ConversationDto[]>>(`${baseAPIURL}/landing/active`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves archived agent-less landing conversations for the current user.
 */
export const getLandingArchivedConversations = () => {
  return axiosInstance
    .get<IHttpResponse<ConversationDto[]>>(`${baseAPIURL}/landing/archived`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves list of chat artifacts.
 */
export const getChatArtifacts = (conversationId: string) => {
  return axiosInstance
    .get<IHttpResponse<ChatArtifactDto[]>>(`${artifactAPIURL}/list/${conversationId}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves list of all chat artifacts.
 */
export const getAllChatArtifacts = () => {
  return axiosInstance
    .get<IHttpResponse<ChatArtifactDto[]>>(`${artifactAPIURL}/list-all`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Retrieves a chat artifact by its ID.
 */
export const getChatArtifact = (chatArtifactId: string) => {
  return axiosInstance
    .get<IHttpResponse<ChatArtifactDto>>(`${artifactAPIURL}/${chatArtifactId}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Prepares the slide pictures of a PowerPoint chat artifact and returns how many there are.
 */
export const getChatArtifactSlides = (chatArtifactId: string) => {
  return axiosInstance
    .get<IHttpResponse<ChatArtifactSlidesDto>>(`${artifactAPIURL}/${chatArtifactId}/slides`, {
      headers: getSpaceHeaders(),
      timeout: SLIDE_TIMEOUT_MS,
    })
    .then((res) => res.data);
};

/**
 * Retrieves one slide picture (PNG, numbered from 1) of a PowerPoint chat artifact.
 */
export const getChatArtifactSlide = (chatArtifactId: string, slideNumber: number) => {
  return axiosInstance
    .get<Blob>(`${artifactAPIURL}/${chatArtifactId}/slides/${slideNumber}`, {
      headers: getSpaceHeaders(),
      responseType: "blob",
      timeout: SLIDE_TIMEOUT_MS,
    })
    .then((res) => res.data);
};

/**
 * Inserts a new chat artifact.
 */
export const createChatArtifact = (insertChatArtifactDto: InsertChatArtifactDto) => {
  return axiosInstance
    .post<IHttpResponse<ChatArtifactDto>>(artifactAPIURL, insertChatArtifactDto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Builds a binary office file from a spec block and stores it as a generated artifact.
 */
export const generateFromSpec = (generateFromSpecDto: GenerateFromSpecDto) => {
  return axiosInstance
    .post<IHttpResponse<ChatArtifactDto>>(
      `${artifactAPIURL}/generate-from-spec`,
      generateFromSpecDto,
      {
        headers: getSpaceHeaders(),
      },
    )
    .then((res) => res.data);
};

/**
 * Updates an existing chat artifact.
 */
export const updateChatArtifact = (updateChatArtifactDto: UpdateChatArtifactDto) => {
  return axiosInstance
    .put<IHttpResponse<ChatArtifactDto>>(artifactAPIURL, updateChatArtifactDto, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Deletes an existing chat artifact.
 */
export const deleteChatArtifact = (chatArtifactId: string, config?: AxiosRequestConfig) => {
  return axiosInstance
    .delete<IHttpResponse<boolean>>(`${artifactAPIURL}/${chatArtifactId}`, {
      ...config,
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Shares a chat artifact, returning its read-only token (idempotent).
 */
export const shareChatArtifact = (chatArtifactId: string) => {
  return axiosInstance
    .post<IHttpResponse<string>>(
      `${artifactAPIURL}/${chatArtifactId}/share`,
      {},
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Stops sharing a chat artifact, invalidating its link.
 */
export const unshareChatArtifact = (chatArtifactId: string) => {
  return axiosInstance
    .post<IHttpResponse<boolean>>(
      `${artifactAPIURL}/${chatArtifactId}/unshare`,
      {},
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);
};

/**
 * Gets a shared chat artifact by its read-only token.
 */
export const getSharedChatArtifact = (shareToken: string) => {
  return axiosInstance
    .get<IHttpResponse<ChatArtifactDto>>(`${artifactAPIURL}/shared/${shareToken}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};

/**
 * Deletes multiple chat artifacts by their IDs.
 */
export const deleteMultipleChatArtifacts = (
  chatArtifactIds: string[],
  config?: AxiosRequestConfig,
) => {
  return axiosInstance
    .post<IHttpResponse<number>>(`${artifactAPIURL}/delete-multiple`, chatArtifactIds, {
      ...config,
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
};
