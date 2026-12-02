import { type TableCNQueryKeys, useTableCN } from "@avplatform/ui/table-cn";
import { ColumnDef, InitialTableState } from "@tanstack/react-table";

import { TABLE_KEY } from "../constants";
import {
  AGENTS_SEARCH_COLUMNS,
  AGENTS_TABLE_INITIAL_STATE,
} from "../constants/agents-table.constant";
import { AgentRow } from "../types/agent-row.type";

type UseAgentsTableOptions = {
  agents: AgentRow[];
  columns: ColumnDef<AgentRow>[];
  searchText: string;
  onSearchTextChange: (searchText: string) => void;
  /** Table state key; the Assigned and Build tables keep separate URL state. */
  tableKey?: string;
  queryKeys?: TableCNQueryKeys;
  /** False for Assigned, which has no sorting. */
  enableSorting?: boolean;
  /** Initial table state override, e.g. a larger page size without a pager. */
  initialState?: InitialTableState;
};

const getAgentRowId = (flow: AgentRow) => flow.id ?? "";

/**
 * Agents table of the Agents and folder pages: searches names, keeps the page, page size, and
 * sorting in the URL, and remembers column visibility and sorting in this browser.
 */
export const useAgentsTable = ({
  agents,
  columns,
  searchText,
  onSearchTextChange,
  tableKey = TABLE_KEY,
  queryKeys,
  enableSorting,
  initialState = AGENTS_TABLE_INITIAL_STATE,
}: UseAgentsTableOptions) =>
  useTableCN({
    data: agents,
    columns,
    getRowId: getAgentRowId,
    enableRowSelection: (row) => row.original.hasStudioLink !== false,
    enableSorting,
    initialState,
    persistKey: tableKey,
    queryKeys,
    searchColumns: AGENTS_SEARCH_COLUMNS,
    globalFilter: searchText,
    onGlobalFilterChange: onSearchTextChange,
  });
