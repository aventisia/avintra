import { EmptyState } from "@avplatform/ui";
import { TableCNPagination, TableCNToolbar, useTableCN } from "@avplatform/ui/table-cn";
import { Fragment, type ReactNode } from "react";

import { TOOLS_INITIAL_STATE, TOOLS_PAGE_SIZE_OPTIONS } from "../constants/tools-table.constants";
import { type ToolDto } from "../dtos/tool.dto";
import { buildToolSections } from "../utils/tool-sections.util";
import { toolsTableColumns } from "./ToolsTableColumns";

const PAGINATION_PROPS = {
  pageSizeOptions: TOOLS_PAGE_SIZE_OPTIONS,
  rowLabels: { singular: "Tool", plural: "Tools" },
};

type ToolsLibraryPanelProps = {
  tools: ToolDto[];
  isLoading: boolean;
  isError: boolean;
  /** Browser storage key for sorting/visibility state. */
  persistKey: string;
  /** Renders one tool card; the page owns its domain state and actions. */
  renderCard: (tool: ToolDto) => ReactNode;
};

/**
 * Paginated, searchable library grid shared by the tenant-admin and super-admin
 * tool libraries, split into Popular Tools and All Other Tools.
 */
export const ToolsLibraryPanel = ({
  tools,
  isLoading,
  isError,
  persistKey,
  renderCard,
}: ToolsLibraryPanelProps) => {
  const { table } = useTableCN({
    data: tools,
    columns: toolsTableColumns(),
    getRowId: (tool) => tool.id ?? "",
    initialState: TOOLS_INITIAL_STATE,
    persistKey,
    searchColumns: ["name", "description"],
  });

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        {[...Array(9)].map((_, index) => (
          <div key={index} className="h-28 animate-pulse rounded-lg border border-line bg-sunken" />
        ))}
      </div>
    );
  }

  if (isError) {
    return (
      <p
        role="alert"
        className="rounded-lg border border-bad/30 bg-bad/5 px-4 py-3 text-sm text-bad"
      >
        The tool library could not be loaded. Refresh the page to try again.
      </p>
    );
  }

  const needle = String(table.getState().globalFilter ?? "").trim();
  const pageRows = table.getRowModel().rows;

  return (
    <div className="space-y-4">
      <TableCNToolbar table={table} searchPlaceholder="Search tools..." withViewOptions={false} />

      {pageRows.length === 0 ? (
        <EmptyState
          className="rounded-lg border bg-surface py-8"
          primaryMessage="No tools found"
          secondaryMessage={needle ? "Try a different search." : undefined}
        />
      ) : (
        <div className="space-y-4">
          {buildToolSections(pageRows).map((section) => (
            <section key={section.key} className="space-y-2">
              <h3 className="ml-1 text-sm font-semibold text-ink">{section.title}</h3>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                {section.rows.map((row) => (
                  <Fragment key={row.id}>{renderCard(row.original)}</Fragment>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}

      <TableCNPagination table={table} {...PAGINATION_PROPS} />
    </div>
  );
};
