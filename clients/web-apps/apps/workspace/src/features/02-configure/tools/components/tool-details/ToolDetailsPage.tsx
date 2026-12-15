import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@avplatform/ui/breadcrumb";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import { cn } from "@avplatform/ui/lib";
import { RecordSheetLoading, RecordSheetUnavailable } from "@avplatform/ui/record-sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@avplatform/ui/tabs";
import { WrenchIcon } from "@phosphor-icons/react";
import { useMemo } from "react";
import { NavLink, useParams, useSearchParams } from "react-router-dom";

import { TABLE_HEADING } from "../../constants/tools-table.constants";
import { ComponentTypeEnum } from "../../enums/component-type-enum";
import { useConnectorCatalog } from "../../hooks/useConnectorCatalog.hook";
import { useFetchToolDetails } from "../../hooks/useFetchToolDetails.hook";
import { useTableTab } from "../../hooks/useTableTab.hook";
import { isConnectorReady } from "../../utils/connector-readiness.util";
import { getToolsListPath } from "../../utils/tool-details-path.util";
import { getToolDisplayName } from "../../utils/tool-name-formatter";
import { normalizeToolOperations } from "../../utils/tool-operations.util";
import { ConnectorConnectDialog } from "../connectors/ConnectorConnectDialog";
import { OperationList } from "./OperationList";
import { ToolDetailsFacts } from "./ToolDetailsFacts";
import { ToolDetailsHero } from "./ToolDetailsHero";
import { ToolSpecification } from "./ToolSpecification";

export type ToolDetailsPageProps = {
  /** List page linked from the breadcrumb; defaults to the Configure tools list. */
  backPath?: string;
  /** Breadcrumb label for the list page. */
  backLabel?: string;
  /** Whether the user's personal Home-chat connector catalog is wired in. */
  manageConnectors?: boolean;
  /** Which state the hero badge reflects for library tools. */
  stateMode?: "tenant" | "platform";
};

/**
 * Tool page: banner, operations and specification tabs, and a details sidebar
 * for custom tools. The operations list carries the personal Home-chat wiring
 * inline when the tool is in the user's catalog.
 */
export const ToolDetailsPage = ({
  backPath,
  backLabel = TABLE_HEADING,
  manageConnectors = true,
  stateMode = "tenant",
}: ToolDetailsPageProps = {}) => {
  const { id = "" } = useParams<{ id: string }>();
  const [searchParams] = useSearchParams();
  const { isPlatformTab } = useTableTab();
  const { tool, isLoading } = useFetchToolDetails(id);
  const catalog = useConnectorCatalog(manageConnectors);
  const dialog = catalog.dialog;
  const entry =
    manageConnectors && tool
      ? catalog.connectors.find(
          (connector) => connector.toolId === tool.id && connector.type === tool.type,
        )
      : undefined;

  const toolName = getToolDisplayName(tool?.name ?? searchParams.get("tool") ?? "") || "Tool";
  const toolsPath = backPath ?? getToolsListPath(isPlatformTab);
  useDocumentTitle(`${toolName} - ${backLabel}`);

  const operations = useMemo(() => normalizeToolOperations(tool), [tool]);

  const addEntry = () => {
    if (!entry || entry.isAdded) return;
    void catalog.addToCatalog(entry);
  };

  const connectEntry = () => {
    if (!entry?.isAdded) return;
    catalog.setDialog({ kind: "connect", connector: entry });
  };

  return (
    <div className="space-y-4 pb-4 pt-[17px]">
      <h2 className="ml-1 flex w-full items-center truncate text-lg font-medium text-ink">
        <Breadcrumb>
          <BreadcrumbList>
            <BreadcrumbItem>
              <BreadcrumbLink asChild>
                <NavLink to={toolsPath}>{backLabel}</NavLink>
              </BreadcrumbLink>
            </BreadcrumbItem>
            <BreadcrumbSeparator />
            <BreadcrumbItem>
              <BreadcrumbPage className="max-w-64 truncate">{toolName}</BreadcrumbPage>
            </BreadcrumbItem>
          </BreadcrumbList>
        </Breadcrumb>
      </h2>

      {isLoading && <RecordSheetLoading label="Loading tool details..." />}
      {!isLoading && !tool && <RecordSheetUnavailable Icon={WrenchIcon} recordLabel="Tool" />}
      {tool && (
        <>
          <ToolDetailsHero
            tool={tool}
            operationCount={operations.length}
            isConnected={isConnectorReady(entry)}
            stateMode={stateMode}
          />
          <div
            className={cn(
              "grid items-start gap-4",
              tool.type === ComponentTypeEnum.Custom && "lg:grid-cols-[minmax(0,1fr)_22rem]",
            )}
          >
            <Tabs defaultValue="operations" className="min-w-0">
              <TabsList>
                <TabsTrigger value="operations">
                  Operations
                  <span className="rounded-sm bg-sunken px-1.5 font-mono text-[11px] tabular-nums text-muted-foreground ring-1 ring-inset ring-line">
                    {operations.length}
                  </span>
                </TabsTrigger>
                {tool.openApiSpec && <TabsTrigger value="specification">Specification</TabsTrigger>}
              </TabsList>
              <TabsContent value="operations" className="mt-3">
                <OperationList
                  operations={operations}
                  wiring={
                    entry
                      ? {
                          entry,
                          onSaveActions: async (actions) => {
                            if (!entry.userToolId) throw new Error("Connector not found.");
                            await catalog.saveActions(entry.userToolId, actions);
                          },
                          onAdd: addEntry,
                          onConnect: connectEntry,
                          connectBusy: catalog.busyToolId === tool.id,
                        }
                      : undefined
                  }
                />
              </TabsContent>
              {tool.openApiSpec && (
                <TabsContent value="specification" className="mt-3">
                  <ToolSpecification spec={tool.openApiSpec} />
                </TabsContent>
              )}
            </Tabs>
            {tool.type === ComponentTypeEnum.Custom && (
              <div className="lg:sticky lg:top-4 lg:mt-12">
                <ToolDetailsFacts tool={tool} />
              </div>
            )}
          </div>
        </>
      )}

      {manageConnectors && dialog?.kind === "connect" && (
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
