import {
  TABLE_CN_ACTIONS_COLUMN_ID,
  TableCNColumnHeader,
  TableCNRowActionsMenu,
  getTableCNSelectColumn,
} from "@avplatform/ui/table-cn";
import { formatDate } from "@avplatform/ui/utils";
import { ColumnDef, HeaderContext } from "@tanstack/react-table";

import { AgentRunControl, AgentStatusBadge } from "../components/run-agent/AgentRunControl";
import { AGENT_PLATFORMS, AGENT_TYPES } from "../constants/agent-attributes.constant";
import { getColumnName } from "../constants/column-display-names";
import { FoldersTableRowDto } from "../dtos/folders-table-row.dto";
import { AgentFilterOptions } from "../types/agent-filter-options.type";
import { AgentRow } from "../types/agent-row.type";
import { getAgentPlatform } from "../utils/agent-attributes.util";
import {
  AccessLevelCell,
  AgentNameCell,
  AgentPlatformCell,
  AgentTypeCell,
  CreatorCell,
} from "./agent-cells/AgentTableCells";
import { FlowRowActionItems } from "./flow-row-actions/FlowRowActionItems";

const renderHeader =
  (columnKey: string) =>
  ({ column }: HeaderContext<AgentRow, unknown>) => (
    <TableCNColumnHeader column={column} label={getColumnName(columnKey)} />
  );

const getLabelMeta = (columnKey: string) => ({ label: getColumnName(columnKey) });

type FlowsTableColumnsOptions = {
  /** Access-level options; only Build rows show the Access column. */
  filterOptions?: AgentFilterOptions;
  /** Folders by id; when given, agents in a folder show a chip linking to it. */
  folderById?: ReadonlyMap<string, FoldersTableRowDto>;
  /** False for Assigned rows: no selection and no developer actions. */
  canManageActions?: boolean;
  /** True for Assigned rows: show machine status and the Run action. */
  canRun?: boolean;
  /** True for Build rows: show Access, Created by and Created on. */
  showBuildMetadata?: boolean;
  /** False for Assigned rows: no column filters. */
  withFilters?: boolean;
};

/**
 * Columns of an agents table, with toolbar filters for type, platform, and access. Build rows
 * carry the ownership and action columns; Assigned rows carry status and Run instead.
 */
export const flowsTableColumns = ({
  filterOptions,
  folderById,
  canManageActions = true,
  canRun = false,
  showBuildMetadata = true,
  withFilters = true,
}: FlowsTableColumnsOptions): ColumnDef<AgentRow>[] => [
  ...(canManageActions
    ? [getTableCNSelectColumn<AgentRow>({ enableHiding: true, meta: getLabelMeta("select") })]
    : []),
  {
    accessorKey: "name",
    meta: getLabelMeta("name"),
    header: renderHeader("name"),
    cell: ({ row, table }) => (
      <AgentNameCell
        flow={row.original}
        searchText={String(table.getState().globalFilter ?? "")}
        folder={row.original.folderId ? folderById?.get(row.original.folderId) : undefined}
        showLink={row.original.hasStudioLink !== false}
      />
    ),
  },
  ...(canRun
    ? [
        {
          id: "status",
          accessorFn: (row: AgentRow) => row.run?.status,
          meta: getLabelMeta("status"),
          header: renderHeader("status"),
          cell: ({ row }: { row: { original: AgentRow } }) =>
            row.original.run?.kind === "automation" ? (
              <AgentStatusBadge status={row.original.run.status} />
            ) : null,
        },
        {
          id: "run",
          meta: getLabelMeta("run"),
          header: renderHeader("run"),
          enableSorting: false,
          cell: ({ row }: { row: { original: AgentRow } }) =>
            row.original.run ? (
              <AgentRunControl run={row.original.run} flowName={row.original.name} />
            ) : null,
        },
      ]
    : []),
  {
    accessorKey: "type",
    meta: withFilters
      ? {
          ...getLabelMeta("type"),
          variant: "multiSelect",
          options: AGENT_TYPES.map(({ value, label, icon }) => ({ value, label, icon })),
        }
      : getLabelMeta("type"),
    header: renderHeader("type"),
    cell: ({ row }) => <AgentTypeCell type={String(row.original.type)} />,
  },
  {
    id: "supportedPlatform",
    accessorFn: getAgentPlatform,
    meta: withFilters
      ? {
          ...getLabelMeta("supportedPlatform"),
          variant: "multiSelect",
          options: AGENT_PLATFORMS,
        }
      : getLabelMeta("supportedPlatform"),
    header: renderHeader("supportedPlatform"),
    cell: ({ row }) => <AgentPlatformCell platform={getAgentPlatform(row.original)} />,
  },
  ...(showBuildMetadata
    ? [
        {
          accessorKey: "accessLevel",
          meta: withFilters
            ? {
                ...getLabelMeta("accessLevel"),
                variant: "multiSelect",
                options: filterOptions?.accessLevel ?? [],
              }
            : getLabelMeta("accessLevel"),
          header: renderHeader("accessLevel"),
          cell: ({ row }: { row: { original: AgentRow } }) => (
            <AccessLevelCell accessLevel={row.original.accessLevel} />
          ),
        },
        {
          accessorKey: "createdBy",
          meta: getLabelMeta("createdBy"),
          header: renderHeader("createdBy"),
          cell: ({ row }: { row: { original: AgentRow } }) => (
            <CreatorCell name={row.original.createdBy} />
          ),
        },
        {
          accessorKey: "createdOn",
          meta: getLabelMeta("createdOn"),
          header: renderHeader("createdOn"),
          cell: ({ row }: { row: { original: AgentRow } }) => (
            <span
              className="font-mono text-[12.5px] tabular-nums text-ink-2"
              title={formatDate(row.original.createdOn, true)}
            >
              {formatDate(row.original.createdOn)}
            </span>
          ),
        },
      ]
    : []),
  ...(canManageActions
    ? [
        {
          id: TABLE_CN_ACTIONS_COLUMN_ID,
          header: () => <span className="sr-only">Actions</span>,
          cell: ({ row }: { row: { original: AgentRow } }) =>
            row.original.hasStudioLink === false ? null : (
              <TableCNRowActionsMenu
                ariaLabel={`Open actions for ${row.original.name}`}
                contentClassName="w-44 min-w-44"
              >
                <FlowRowActionItems
                  rowId={row.original.id || "rowId"}
                  name={row.original.name}
                  accessLevel={row.original.accessLevel}
                  isTenantWideAccess={row.original.isTenantWideAccess || false}
                  folderId={row.original.folderId}
                  isArchived={row.original.isArchived || false}
                  isPublished={row.original.isPublished || false}
                />
              </TableCNRowActionsMenu>
            ),
          size: 48,
          enableHiding: false,
          enableSorting: false,
          meta: { headerClassName: "pl-1 pr-3", cellClassName: "pl-1 pr-3" },
        },
      ]
    : []),
];
