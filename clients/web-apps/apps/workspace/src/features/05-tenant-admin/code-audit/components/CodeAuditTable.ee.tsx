import { EmptyState, Skeleton } from "@avplatform/ui";
import { Badge } from "@avplatform/ui/badge";
import { Button } from "@avplatform/ui/buttons";
import {
  TableExt,
  TableExtBody,
  TableExtCell,
  TableExtHead,
  TableExtHeader,
  TableExtRow,
} from "@avplatform/ui/table";
import { formatDate } from "@avplatform/ui/utils";
import { CaretLeftIcon, CaretRightIcon, WarningCircleIcon } from "@phosphor-icons/react";

import type { CodeAuditEntryRowDto } from "../dtos/code-audit.dto.ee";
import {
  formatDurationMs,
  getOutcomeBadgeVariant,
  getOutcomeLabel,
  getPersonName,
  getSourceLabel,
} from "../utils/code-audit.util.ee";

type CodeAuditTableProps = {
  rows: CodeAuditEntryRowDto[];
  isLoading: boolean;
  isError: boolean;
  page: number;
  totalPages: number;
  totalCount: number;
  onPageChange: (page: number) => void;
  onSelectEntry: (entryId: string) => void;
};

export const CodeAuditTable = ({
  rows,
  isLoading,
  isError,
  page,
  totalPages,
  totalCount,
  onPageChange,
  onSelectEntry,
}: CodeAuditTableProps) => {
  if (isLoading) {
    return <Skeleton className="h-72 w-full rounded-md" />;
  }
  if (isError) {
    return (
      <EmptyState
        Icon={WarningCircleIcon}
        primaryMessage="Couldn't load code audit entries"
        secondaryMessage="Refresh the page to try again."
        className="h-52"
      />
    );
  }
  if (rows.length === 0) {
    return (
      <EmptyState
        Icon={WarningCircleIcon}
        primaryMessage="No code runs found"
        secondaryMessage="Runs appear here when workspace members use the code sandbox in Home chat."
        className="h-52"
      />
    );
  }

  return (
    <div className="overflow-hidden rounded-lg border border-line bg-surface">
      <TableExt>
        <TableExtHeader>
          <TableExtRow>
            <TableExtHead>When</TableExtHead>
            <TableExtHead>Person</TableExtHead>
            <TableExtHead>Conversation or automation</TableExtHead>
            <TableExtHead>Outcome</TableExtHead>
            <TableExtHead>Duration</TableExtHead>
            <TableExtHead>Files</TableExtHead>
            <TableExtHead>
              <span className="sr-only">Actions</span>
            </TableExtHead>
          </TableExtRow>
        </TableExtHeader>
        <TableExtBody>
          {rows.map((row) => (
            <TableExtRow
              key={row.id}
              className="cursor-pointer"
              onClick={() => onSelectEntry(row.id)}
            >
              <TableExtCell className="whitespace-nowrap">
                {formatDate(row.timestamp, true)}
              </TableExtCell>
              <TableExtCell>
                <span title={row.userName ?? undefined}>{getPersonName(row)}</span>
              </TableExtCell>
              <TableExtCell className="max-w-64">
                <span
                  className="block truncate"
                  title={row.jobId ? `Run ${row.jobId}` : (row.conversationTitle ?? undefined)}
                >
                  {getSourceLabel(row)}
                </span>
              </TableExtCell>
              <TableExtCell>
                <Badge variant={getOutcomeBadgeVariant(row.outcome)}>
                  {getOutcomeLabel(row.outcome)}
                </Badge>
              </TableExtCell>
              <TableExtCell className="whitespace-nowrap">
                {formatDurationMs(row.durationMs)}
              </TableExtCell>
              <TableExtCell>{row.filesCount}</TableExtCell>
              <TableExtCell>
                <Button
                  variant="link"
                  onClick={(event) => {
                    event.stopPropagation();
                    onSelectEntry(row.id);
                  }}
                >
                  View code
                </Button>
              </TableExtCell>
            </TableExtRow>
          ))}
        </TableExtBody>
      </TableExt>
      <div className="flex items-center justify-between gap-3 border-t border-line px-3 py-2 text-body-sm text-muted-foreground">
        <span>
          Page {page} of {totalPages} · {totalCount} run{totalCount === 1 ? "" : "s"}
        </span>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={page <= 1}
            onClick={() => onPageChange(Math.max(1, page - 1))}
          >
            <CaretLeftIcon className="size-3.5" />
            Previous
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={page >= totalPages}
            onClick={() => onPageChange(page + 1)}
          >
            Next
            <CaretRightIcon className="size-3.5" />
          </Button>
        </div>
      </div>
    </div>
  );
};
