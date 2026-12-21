import { toast } from "@avplatform/ui/sonner";
import { downloadBlob, getMutationErrorMessage } from "@avplatform/ui/utils";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  exportCodeAuditEntries,
  getCodeAuditEntries,
  getCodeAuditEntry,
  getCodeAuditRetention,
  saveCodeAuditRetention,
} from "../apis/code-audit.apis.ee";
import { CODE_AUDIT_QUERY_KEY } from "../constants/code-audit.constant.ee";
import type { CodeAuditFilterDto } from "../dtos/code-audit.dto.ee";
import { buildCodeAuditExportFileName } from "../utils/code-audit.util.ee";

const RETENTION_QUERY_KEY = [...CODE_AUDIT_QUERY_KEY, "retention"] as const;

/** Fetches a filtered page of code audit entries, keeping the previous page while the next loads. */
export const useCodeAuditTrail = (filter: CodeAuditFilterDto, enabled = true) =>
  useQuery({
    queryKey: [...CODE_AUDIT_QUERY_KEY, "entries", filter],
    queryFn: () => getCodeAuditEntries(filter),
    enabled,
    staleTime: 0,
    retry: false,
    placeholderData: keepPreviousData,
  });

/** Fetches one code audit entry with its redacted code and output. */
export const useCodeAuditEntry = (entryId: string | null) =>
  useQuery({
    queryKey: [...CODE_AUDIT_QUERY_KEY, "entry", entryId],
    queryFn: () => getCodeAuditEntry(entryId!),
    enabled: Boolean(entryId),
    staleTime: 0,
    retry: false,
  });

/** Reads and saves the workspace's code audit retention period. */
export const useCodeAuditRetention = () => {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: RETENTION_QUERY_KEY,
    queryFn: getCodeAuditRetention,
    staleTime: 0,
    retry: false,
  });

  const saveMutation = useMutation({
    mutationFn: saveCodeAuditRetention,
    onSuccess: (response) => {
      queryClient.setQueryData(RETENTION_QUERY_KEY, response);
      toast.success("Retention saved.");
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });

  return { query, saveMutation };
};

/** Exports the filtered code audit trail as a CSV download. */
export const useExportCodeAudit = () =>
  useMutation({
    mutationFn: exportCodeAuditEntries,
    onSuccess: (blob) => {
      downloadBlob(blob, buildCodeAuditExportFileName());
      toast.success("Code audit trail exported.");
    },
    onError: (error) => toast.error(getMutationErrorMessage(error)),
  });
