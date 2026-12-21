import { searchUsers } from "@avplatform/ui/apis/search-users-apis";
import { IHttpResponse } from "@avplatform/ui/dtos";

import { axiosInstance } from "@/react-toolkit/lib/axios-instance";
import { getSpaceHeaders } from "@/utils/space-headers";

import {
  CodeAuditConversationOptionDto,
  CodeAuditEntryDetailDto,
  CodeAuditEntryPageDto,
  CodeAuditFilterDto,
  CodeAuditRetentionDto,
} from "../dtos/code-audit.dto.ee";
import { buildCodeAuditExportBody, buildCodeAuditParams } from "../utils/code-audit.util.ee";

const baseAPIURL: string = `${import.meta.env.VITE_WORKSPACE_API_PATH}/code-audit`;

/** Retrieves a filtered page of the workspace's code audit entries. */
export const getCodeAuditEntries = (filter: CodeAuditFilterDto) =>
  axiosInstance
    .get<IHttpResponse<CodeAuditEntryPageDto>>(`${baseAPIURL}/list`, {
      params: buildCodeAuditParams(filter),
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);

/** Retrieves one code audit entry with its redacted code and output. */
export const getCodeAuditEntry = (entryId: string) =>
  axiosInstance
    .get<IHttpResponse<CodeAuditEntryDetailDto>>(`${baseAPIURL}/${entryId}`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);

/** Searches workspace users who may have run code. */
export const searchCodeAuditUsers = (query: string) =>
  searchUsers(query, true, false, getSpaceHeaders()).then((res) => res.data ?? []);

/** Retrieves conversations that have code audit entries. */
export const searchCodeAuditConversations = (query: string = "") =>
  axiosInstance
    .get<IHttpResponse<CodeAuditConversationOptionDto[]>>(`${baseAPIURL}/conversations`, {
      params: query ? { query } : undefined,
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data?.data ?? []);

/** Retrieves the workspace's code audit retention period. */
export const getCodeAuditRetention = () =>
  axiosInstance
    .get<IHttpResponse<CodeAuditRetentionDto>>(`${baseAPIURL}/retention`, {
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);

/** Saves the workspace's code audit retention period. */
export const saveCodeAuditRetention = (retentionDays: number) =>
  axiosInstance
    .put<IHttpResponse<CodeAuditRetentionDto>>(
      `${baseAPIURL}/retention`,
      { retentionDays },
      { headers: getSpaceHeaders() },
    )
    .then((res) => res.data);

/** Downloads the filtered code audit entries as CSV. */
export const exportCodeAuditEntries = (filter: CodeAuditFilterDto) =>
  axiosInstance
    .post<Blob>(`${baseAPIURL}/export`, buildCodeAuditExportBody(filter), {
      responseType: "blob",
      headers: getSpaceHeaders(),
    })
    .then((res) => res.data);
