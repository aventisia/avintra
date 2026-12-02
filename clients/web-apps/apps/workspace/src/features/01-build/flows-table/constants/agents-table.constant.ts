import { TABLE_CN_ACTIONS_COLUMN_ID, TableCNRowLabels } from "@avplatform/ui/table-cn";
import { InitialTableState } from "@tanstack/react-table";

import { columnVisibilityState } from "./column-visibility-state";

export const AGENTS_SEARCH_COLUMNS = ["name"];

export const ASSIGNED_AGENTS_TABLE_KEY = "flows-assigned";

export const ASSIGNED_AGENTS_TABLE_QUERY_KEYS = {
  page: "assignedPage",
  perPage: "assignedPerPage",
  sort: "assignedSort",
};

export const AGENTS_PAGE_SIZE_OPTIONS = [10, 20, 50, 100, 200, 500, 1000];

export const AGENTS_ROW_LABELS: TableCNRowLabels = { singular: "agent", plural: "agents" };

export const AGENTS_TABLE_INITIAL_STATE: InitialTableState = {
  pagination: { pageIndex: 0, pageSize: 50 },
  columnVisibility: columnVisibilityState,
  columnPinning: { right: [TABLE_CN_ACTIONS_COLUMN_ID] },
};

// shortcut: Assigned lists show up to 1000 versions without a pager; raise if a user can exceed it.
export const ASSIGNED_AGENTS_TABLE_INITIAL_STATE: InitialTableState = {
  ...AGENTS_TABLE_INITIAL_STATE,
  pagination: { pageIndex: 0, pageSize: 1000 },
};
