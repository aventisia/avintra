import { TableCNPagination, TableCNToolbar, useTableCN } from "@avplatform/ui/table-cn";
import { useMemo } from "react";

import {
  TABLE_KEY,
  TOOLS_INITIAL_STATE,
  TOOLS_PAGE_SIZE_OPTIONS,
} from "../constants/tools-table.constants";
import { type ConnectorToolDto } from "../dtos/connector-tool.dto";
import { type ToolDto } from "../dtos/tool.dto";
import { ComponentTypeEnum } from "../enums/component-type-enum";
import { useConnectorCatalog } from "../hooks/useConnectorCatalog.hook";
import { useFetchTools } from "../hooks/useFetchTools.hook";
import { buildToolSections } from "../utils/tool-sections.util";
import { LibraryToolCard } from "./LibraryToolCard";
import { toolsTableColumns } from "./ToolsTableColumns";
import { ConnectorCard } from "./connectors/ConnectorCard";
import { ConnectorConnectDialog } from "./connectors/ConnectorConnectDialog";

const PAGINATION_PROPS = {
  pageSizeOptions: TOOLS_PAGE_SIZE_OPTIONS,
  rowLabels: { singular: "Tool", plural: "Tools" },
};

/**
 * The Library tab: the user's connected catalog on top, then the library
 * tools in Popular Tools and All Other Tools sections with a Connect button,
 * paginated like the tools table.
 */
export const LibraryPanel = () => {
  const { data, isLoading: isToolsLoading, isError: isToolsError } = useFetchTools();
  const catalog = useConnectorCatalog();
  const dialog = catalog.dialog;

  // Anything actually connected lives in Connected above, so the
  // Popular/All sections only list what is not connected yet. Added but
  // not yet connected tools stay below until the credential exists.
  const connectedToolIds = useMemo(
    () =>
      new Set(
        catalog.connectors
          .filter((connector) => connector.isAdded && connector.credentialId)
          .map((connector) => connector.toolId),
      ),
    [catalog.connectors],
  );
  const libraryTools = useMemo(
    () => (data?.data ?? []).filter((tool) => !(tool.id && connectedToolIds.has(tool.id))),
    [data, connectedToolIds],
  );

  // Search, paging and sectioning match the tools table; the page rows feed Popular/All.
  const { table } = useTableCN({
    data: libraryTools,
    columns: toolsTableColumns(),
    getRowId: (tool) => tool.id ?? "",
    initialState: TOOLS_INITIAL_STATE,
    persistKey: TABLE_KEY,
    searchColumns: ["name"],
  });

  const needle = String(table.getState().globalFilter ?? "")
    .trim()
    .toLowerCase();
  const pageRows = table.getRowModel().rows;
  const connected = useMemo(
    () =>
      catalog.connectors.filter(
        (connector) =>
          connector.isAdded &&
          connector.credentialId &&
          (!needle ||
            connector.name.toLowerCase().includes(needle) ||
            (connector.description ?? "").toLowerCase().includes(needle)),
      ),
    [catalog.connectors, needle],
  );
  const entryByToolId = useMemo(
    () =>
      new Map(
        catalog.connectors
          .filter((connector) => connector.type === ComponentTypeEnum.Platform)
          .map((connector) => [connector.toolId, connector]),
      ),
    [catalog.connectors],
  );

  const addTool = (tool: ToolDto) => {
    const entry = tool.id ? entryByToolId.get(tool.id) : undefined;
    if (entry) {
      if (entry.isAdded) return;
      void catalog.addToCatalog(entry);
      return;
    }
    if (!tool.id) return;
    const stub: Pick<ConnectorToolDto, "toolId" | "type" | "name"> = {
      toolId: tool.id,
      type: ComponentTypeEnum.Platform,
      name: tool.name,
    };
    void catalog.addToCatalog(stub);
  };

  const connectTool = (tool: ToolDto) => {
    const entry = tool.id ? entryByToolId.get(tool.id) : undefined;
    if (entry?.isAdded) catalog.setDialog({ kind: "connect", connector: entry });
  };

  if (isToolsLoading || catalog.isLoading) {
    return (
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        {[...Array(6)].map((_, index) => (
          <div key={index} className="h-36 animate-pulse rounded-lg border border-line bg-sunken" />
        ))}
      </div>
    );
  }

  if (isToolsError || catalog.isError) {
    return (
      <p
        role="alert"
        className="rounded-lg border border-bad/30 bg-bad/5 px-4 py-3 text-sm text-bad"
      >
        The library could not be loaded. Refresh the page to try again.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <p className="max-w-2xl text-[12.5px] leading-5 text-muted-foreground">
        Add a library tool to use it from Home chat, then Connect it with your own account. Only you
        can see or use your personal connections.
      </p>
      <TableCNToolbar table={table} searchPlaceholder="Search tools..." withViewOptions={false} />

      {connected.length === 0 && pageRows.length === 0 ? (
        <p className="rounded-lg border border-line bg-surface px-4 py-8 text-center text-sm text-muted-foreground">
          {needle ? "No tools match your search." : "No library tools are available."}
        </p>
      ) : (
        <div className="space-y-4">
          {connected.length > 0 && (
            <section className="space-y-2">
              <h3 className="ml-1 text-sm font-semibold text-ink">
                Connected ({connected.length})
              </h3>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                {connected.map((connector) => (
                  <ConnectorCard
                    key={`${connector.type}-${connector.toolId}`}
                    connector={connector}
                    isBusy={catalog.busyToolId === connector.toolId}
                    onRemove={() => void catalog.removeFromCatalog(connector)}
                    onConnect={() => catalog.setDialog({ kind: "connect", connector })}
                    onReconnect={() => void catalog.reconnectCatalog(connector)}
                  />
                ))}
              </div>
            </section>
          )}
          {buildToolSections(pageRows).map((section) => (
            <section key={section.key} className="space-y-2">
              <h3 className="ml-1 text-sm font-semibold text-ink">{section.title}</h3>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                {section.rows.map((row) => {
                  const rowEntry = row.original.id ? entryByToolId.get(row.original.id) : undefined;
                  return (
                    <LibraryToolCard
                      key={row.id}
                      tool={row.original}
                      entry={rowEntry}
                      isBusy={catalog.busyToolId === (row.original.id ?? "")}
                      onAdd={() => addTool(row.original)}
                      onConnect={() => connectTool(row.original)}
                      onRemove={() => {
                        if (rowEntry) void catalog.removeFromCatalog(rowEntry);
                      }}
                    />
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      )}

      <TableCNPagination table={table} {...PAGINATION_PROPS} />

      {dialog?.kind === "connect" && (
        <ConnectorConnectDialog
          connector={dialog.connector}
          onOAuthConnect={() => catalog.startOAuth(dialog.connector)}
          onKeyConnect={(name, credentialData) =>
            catalog.saveKey(dialog.connector, name, credentialData)
          }
          onAttachCredential={async (credentialId) => {
            if (!dialog.connector.userToolId) throw new Error("Connector not found.");
            await catalog.attachCredential(dialog.connector.userToolId, credentialId);
          }}
          onClose={() => catalog.setDialog(null)}
        />
      )}
    </div>
  );
};
