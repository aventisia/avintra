import { TableCN, TableCNPagination } from "@avplatform/ui/table-cn";
import { Table } from "@tanstack/react-table";
import type { ReactNode } from "react";

import { AgentAvatar } from "@/components/AgentAvatar";

import { AGENTS_PAGE_SIZE_OPTIONS, AGENTS_ROW_LABELS } from "../constants/agents-table.constant";
import { AGENT_DRAG_PREVIEW_ID } from "../constants/folder-motion.constant";
import { FoldersTableRowDto } from "../dtos/folders-table-row.dto";
import { FlowsViewMode } from "../hooks/useFlowsView";
import { AgentRow } from "../types/agent-row.type";
import { getAgentDragProps } from "../utils/agent-drag.util";
import { FlowCard } from "./FlowCard";
import { FlowsBulkActions } from "./FlowsBulkActions";

type AgentsListViewProps = {
  table: Table<AgentRow>;
  view: FlowsViewMode;
  emptyState: ReactNode;
  /** Table label for assistive technology; the page can show two lists. */
  label?: string;
  /** Folders by id; when given, agents in a folder show a chip linking to it. */
  folderById?: ReadonlyMap<string, FoldersTableRowDto>;
  /** False for Assigned rows, whose cards show no developer actions. */
  showActions?: boolean;
  /** False for Assigned rows, whose cards show no Build access level. */
  showAccessLevel?: boolean;
  /** False for Assigned rows, which cannot be dragged between folders. */
  showDragPreview?: boolean;
  /** False for Assigned rows, which have no pager. */
  showPagination?: boolean;
};

const AGENTS_PAGINATION_PROPS = {
  pageSizeOptions: AGENTS_PAGE_SIZE_OPTIONS,
  rowLabels: AGENTS_ROW_LABELS,
};

const AgentDragPreview = () => (
  <div
    id={AGENT_DRAG_PREVIEW_ID}
    aria-hidden="true"
    className="pointer-events-none fixed left-[-9999px] top-0 flex max-w-64 items-center gap-2 rounded-lg bg-popover py-1.5 pl-1.5 pr-3 shadow-pop ring-1 ring-line"
  >
    <AgentAvatar size="sm" />
    <span data-agent-name className="truncate text-[13px] font-medium text-ink" />
  </div>
);

/**
 * Grid or table view of an agents list with its empty state and pagination, shared by the
 * main Agents page and the folder page. Selecting agents (table view) shows the bulk actions.
 */
export const AgentsListView = ({
  table,
  view,
  emptyState,
  label = "Agents",
  folderById,
  showActions = true,
  showAccessLevel = true,
  showDragPreview = true,
  showPagination = true,
}: AgentsListViewProps) => {
  const rows = table.getRowModel().rows;
  const searchText = String(table.getState().globalFilter ?? "");

  if (rows.length === 0) return <>{emptyState}</>;

  return (
    <>
      {showDragPreview && <AgentDragPreview />}
      {view === "grid" ? (
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-4 md:grid-cols-3 md:gap-5 2xl:grid-cols-4 2xl:gap-6">
            {rows.map((row) => (
              <FlowCard
                key={row.id}
                flow={row.original}
                searchText={searchText}
                folder={row.original.folderId ? folderById?.get(row.original.folderId) : undefined}
                showActions={showActions}
                showAccessLevel={showAccessLevel}
              />
            ))}
          </div>
          {showPagination && <TableCNPagination table={table} {...AGENTS_PAGINATION_PROPS} />}
        </div>
      ) : (
        <TableCN
          table={table}
          label={label}
          showPagination={showPagination}
          getRowProps={(row) => getAgentDragProps(row.original)}
          paginationProps={AGENTS_PAGINATION_PROPS}
          actionBar={<FlowsBulkActions table={table} />}
        />
      )}
    </>
  );
};
