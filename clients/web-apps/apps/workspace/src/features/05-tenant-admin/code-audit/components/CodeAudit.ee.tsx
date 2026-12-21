import { EmptyState, Skeleton } from "@avplatform/ui";
import { Alert } from "@avplatform/ui/alert";
import { Button } from "@avplatform/ui/buttons";
import { Dialog, DialogContent, DialogDefaultHeader } from "@avplatform/ui/dialog";
import { TableCNHeading } from "@avplatform/ui/table-cn";
import type { SearchedUser } from "@avplatform/ui/types/searched-user";
import { formatDate } from "@avplatform/ui/utils";
import { DownloadSimpleIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import { CODE_AUDIT_PAGE_SIZE } from "../constants/code-audit.constant.ee";
import type { CodeAuditConversationOptionDto, CodeAuditFilterDto } from "../dtos/code-audit.dto.ee";
import {
  useCodeAuditEntry,
  useCodeAuditTrail,
  useExportCodeAudit,
} from "../hooks/useCodeAuditTrail.hook.ee";
import {
  dateInputToEndIso,
  dateInputToStartIso,
  getPersonName,
  isDateRangeInvalid,
} from "../utils/code-audit.util.ee";
import { CodeAuditFilterBar } from "./CodeAuditFilterBar.ee";
import { CodeAuditRetention } from "./CodeAuditRetention.ee";
import { CodeAuditRunDetail } from "./CodeAuditRunDetail.ee";
import { CodeAuditTable } from "./CodeAuditTable.ee";

/** Tenant Admin > Code audit: search sandbox runs, open the code that ran, export CSV and set retention. */
export const CodeAudit = () => {
  const [person, setPerson] = useState<SearchedUser | null>(null);
  const [conversation, setConversation] = useState<CodeAuditConversationOptionDto | null>(null);
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [outcome, setOutcome] = useState("all");
  const [page, setPage] = useState(1);
  const [selectedEntryId, setSelectedEntryId] = useState<string | null>(null);

  const dateRangeInvalid = isDateRangeInvalid(fromDate, toDate);
  const filter: CodeAuditFilterDto = {
    userId: person?.id,
    conversationId: conversation?.conversationId,
    from: dateInputToStartIso(fromDate),
    to: dateInputToEndIso(toDate),
    outcome: outcome === "all" ? undefined : outcome,
    page,
    pageSize: CODE_AUDIT_PAGE_SIZE,
  };

  const entriesQuery = useCodeAuditTrail(filter, !dateRangeInvalid);
  const detailQuery = useCodeAuditEntry(selectedEntryId);
  const exportMutation = useExportCodeAudit();

  const entriesData = entriesQuery.data?.data;
  const totalCount = entriesData?.totalCount ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalCount / CODE_AUDIT_PAGE_SIZE));
  const detail = detailQuery.data?.data;

  useEffect(() => {
    if (page > totalPages) {
      setPage(totalPages);
    }
  }, [page, totalPages]);

  const resetPageAfter =
    <T,>(setter: (value: T) => void) =>
    (value: T) => {
      setter(value);
      setPage(1);
    };

  return (
    <div className="space-y-6 pb-6 pt-[17px]">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <TableCNHeading heading="Code audit" />
          <p className="mt-[5px] text-[13px] text-muted-foreground">
            Search code sandbox runs in this workspace, open the code that ran, export the trail,
            and set how long entries are kept.
          </p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <Button
            variant="outline"
            disabled={dateRangeInvalid || exportMutation.isPending}
            onClick={() => exportMutation.mutate(filter)}
          >
            <DownloadSimpleIcon className="size-4" />
            {exportMutation.isPending ? "Exporting..." : "Export CSV"}
          </Button>
          <span className="text-[12px] text-muted-foreground">
            Up to the newest 10,000 matching runs
          </span>
        </div>
      </div>

      <CodeAuditRetention />

      <section className="space-y-3">
        <CodeAuditFilterBar
          person={person}
          conversation={conversation}
          fromDate={fromDate}
          toDate={toDate}
          outcome={outcome}
          onPersonChange={resetPageAfter(setPerson)}
          onConversationChange={resetPageAfter(setConversation)}
          onFromDateChange={resetPageAfter(setFromDate)}
          onToDateChange={resetPageAfter(setToDate)}
          onOutcomeChange={resetPageAfter(setOutcome)}
        />
        {dateRangeInvalid && (
          <Alert
            variant="warning"
            icon={WarningCircleIcon}
            title="Invalid date range"
            description="The From date must be on or before the To date."
          />
        )}
        <CodeAuditTable
          rows={entriesData?.items ?? []}
          isLoading={entriesQuery.isLoading}
          isError={entriesQuery.isError}
          page={page}
          totalPages={totalPages}
          totalCount={totalCount}
          onPageChange={setPage}
          onSelectEntry={setSelectedEntryId}
        />
      </section>

      <Dialog
        open={selectedEntryId !== null}
        onOpenChange={(open) => {
          if (!open) setSelectedEntryId(null);
        }}
      >
        <DialogContent className="max-w-3xl">
          <DialogDefaultHeader
            heading="Run details"
            description={
              detail
                ? `${getPersonName(detail)} · ${formatDate(detail.timestamp, true)}`
                : "Loading run details"
            }
          />
          <div className="max-h-[70vh] overflow-y-auto p-5">
            {detailQuery.isLoading ? (
              <Skeleton className="h-48 w-full rounded-md" />
            ) : detailQuery.isError || !detail ? (
              <EmptyState
                Icon={WarningCircleIcon}
                primaryMessage="Couldn't load run details"
                secondaryMessage="Refresh the page and try again."
                className="h-40"
              />
            ) : (
              <CodeAuditRunDetail detail={detail} />
            )}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
};
