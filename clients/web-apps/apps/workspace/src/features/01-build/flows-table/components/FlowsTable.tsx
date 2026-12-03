import { EmptyState } from "@avplatform/ui";
import { CountToggle } from "@avplatform/ui/count-toggle";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import { cn } from "@avplatform/ui/lib";
import {
  TableCNHeading,
  TableCNSkeleton,
  TableCNSortMenu,
  TableCNToolbar,
} from "@avplatform/ui/table-cn";
import { ViewModeToggle } from "@avplatform/ui/view-mode-toggle";
import { ArchiveIcon } from "@phosphor-icons/react";
import { useMemo, useState } from "react";

import NewAgentIcon from "@/components/NewAgentIcon";
import ResourceUserAccessDialog from "@/features/resource-user-access/components/ResourceUserAccessDialog";
import { pluralize } from "@/utils/pluralize.util";

import { FLOWS_QUERY_KEY, TABLE_HEADING } from "../constants";
import {
  ASSIGNED_AGENTS_TABLE_INITIAL_STATE,
  ASSIGNED_AGENTS_TABLE_KEY,
  ASSIGNED_AGENTS_TABLE_QUERY_KEYS,
} from "../constants/agents-table.constant";
import { useAgentRoles } from "../hooks/useAgentRoles.hook";
import { useAgentRows } from "../hooks/useAgentRows.hook";
import { useAgentsTable } from "../hooks/useAgentsTable.hook";
import { useFlowsView } from "../hooks/useFlowsView";
import { useShowArchived } from "../hooks/useShowArchived.hook";
import { getAgentFilterOptions } from "../utils/agent-attributes.util";
import {
  buildFolderSummaries,
  buildMainPageAgents,
  filterFolderSummaries,
} from "../utils/agents-list-items.util";
import { AgentsCreateButton } from "./AgentsCreateButton";
import { AgentsListView } from "./AgentsListView";
import { FlowsGridSkeleton } from "./FlowsGridSkeleton";
import { flowsTableColumns } from "./FlowsTableColumns";
import { FolderDialogs } from "./folder-dialogs/FolderDialogs";
import { FolderShelf } from "./folder-shelf/FolderShelf";
import { SectionHeading } from "./folder-shelf/SectionHeading";

type AgentsEmptyStateOptions = {
  isSearching: boolean;
  isFiltered: boolean;
  showArchived: boolean;
  hasMatchingFolders: boolean;
  hasAnyAgents: boolean;
  hasArchivedAgents: boolean;
};

const getAgentsEmptyMessage = ({
  isSearching,
  isFiltered,
  showArchived,
  hasMatchingFolders,
  hasAnyAgents,
  hasArchivedAgents,
}: AgentsEmptyStateOptions) => {
  if (isFiltered) {
    return {
      primary: "No agents match these filters",
      secondary: "Try changing or resetting them.",
    };
  }
  if (isSearching) {
    return hasMatchingFolders
      ? { primary: "No agents found", secondary: "Only folders match your search." }
      : { primary: "No agents or folders found", secondary: "Try adjusting your search." };
  }
  if (showArchived) {
    return hasAnyAgents
      ? {
          primary: "Every archived agent is in a folder",
          secondary: "Open a folder above, or turn off the Archived toggle.",
        }
      : {
          primary: "No archived agents",
          secondary: "Turn off the Archived toggle to see active agents.",
        };
  }
  if (hasAnyAgents) {
    return {
      primary: "Every agent is in a folder",
      secondary: "Open a folder above, or create an agent.",
    };
  }
  if (hasArchivedAgents) {
    return {
      primary: "No active agents",
      secondary: "Turn on the Archived toggle to see archived agents.",
    };
  }
  return { primary: "No agents created", secondary: "Click on create agent to get started." };
};

type AgentsSectionHintOptions = {
  isSearching: boolean;
  isFiltered: boolean;
  agentCount: number;
};

const getAgentsSectionHint = ({
  isSearching,
  isFiltered,
  agentCount,
}: AgentsSectionHintOptions) => {
  const hints = [
    isFiltered && `Filtered from ${agentCount}`,
    isSearching && "Including agents in folders",
  ].filter(Boolean);
  return hints.length > 0 ? hints.join(" · ") : undefined;
};

const getAgentsSubtitle = (agentCount: number, folderCount: number) =>
  `${agentCount} ${pluralize(agentCount, "agent")} in ${folderCount} ${pluralize(folderCount, "folder")}`;

type AgentsPageSubtitleOptions = {
  hasTD: boolean;
  hasTU: boolean;
  assignedCount: number;
  buildCount: number;
  folderCount: number;
};

const getAgentsPageSubtitle = ({
  hasTD,
  hasTU,
  assignedCount,
  buildCount,
  folderCount,
}: AgentsPageSubtitleOptions) => {
  if (!hasTD) return `${assignedCount} ${pluralize(assignedCount, "agent")}`;

  const buildSubtitle = getAgentsSubtitle(buildCount, folderCount);
  return hasTU && assignedCount > 0
    ? `${assignedCount} assigned · ${buildSubtitle}`
    : buildSubtitle;
};

/**
 * Renders the Agents page in two separate sections: the versions the user runs (Assigned)
 * and the agents a developer manages (Build), with the folders shelf inside Build.
 *
 * @returns The rendered FlowsTable component.
 */
export const FlowsTable = () => {
  // Set the document title
  useDocumentTitle(TABLE_HEADING);

  // Grid/table view preference (persisted in localStorage)
  const { view, setView } = useFlowsView();

  const { showArchived, setShowArchived } = useShowArchived();

  const { hasTD, hasTU } = useAgentRoles();
  const { allBuildRows, buildRows, assignedRows, folders, isFoldersFailed, isListReady } =
    useAgentRows(showArchived);

  const [searchText, setSearchText] = useState("");
  const isSearching = searchText.trim() !== "";

  const folderSummaries = useMemo(
    () => buildFolderSummaries(buildRows, folders),
    [buildRows, folders],
  );

  const buildAgents = useMemo(
    () => (isListReady ? buildMainPageAgents({ flows: buildRows, folders, isSearching }) : []),
    [isListReady, buildRows, folders, isSearching],
  );
  const archivedCount = useMemo(
    () => allBuildRows.filter((flow) => flow.isArchived).length,
    [allBuildRows],
  );

  const folderById = useMemo(
    () => new Map(folders.map((folder) => [folder.id, folder])),
    [folders],
  );
  const chipFolderById = isSearching ? folderById : undefined;

  const filterOptions = useMemo(() => getAgentFilterOptions(buildAgents), [buildAgents]);
  const buildColumns = useMemo(
    () =>
      flowsTableColumns({
        filterOptions,
        folderById: chipFolderById,
      }),
    [filterOptions, chipFolderById],
  );
  const assignedColumns = useMemo(
    () =>
      flowsTableColumns({
        canManageActions: false,
        canRun: true,
        showBuildMetadata: false,
      }),
    [],
  );

  const { table: buildTable } = useAgentsTable({
    agents: buildAgents,
    columns: buildColumns,
    searchText,
    onSearchTextChange: setSearchText,
  });
  const { table: assignedTable } = useAgentsTable({
    agents: assignedRows,
    columns: assignedColumns,
    searchText,
    onSearchTextChange: setSearchText,
    tableKey: ASSIGNED_AGENTS_TABLE_KEY,
    queryKeys: ASSIGNED_AGENTS_TABLE_QUERY_KEYS,
    enableSorting: false,
    initialState: ASSIGNED_AGENTS_TABLE_INITIAL_STATE,
  });

  const toolbarTable = hasTD ? buildTable : assignedTable;
  const shelfSummaries = filterFolderSummaries(folderSummaries, searchText);
  const isFiltered = toolbarTable.getState().columnFilters.length > 0;

  const buildEmptyMessage = getAgentsEmptyMessage({
    isSearching,
    isFiltered,
    showArchived,
    hasMatchingFolders: shelfSummaries.length > 0,
    hasAnyAgents: buildRows.length > 0,
    hasArchivedAgents: archivedCount > 0,
  });
  const assignedEmptyMessage = isFiltered
    ? { primary: "No agents match these filters", secondary: "Try changing or resetting them." }
    : isSearching
      ? { primary: "No agents found", secondary: "Try adjusting your search." }
      : {
          primary: "No agents assigned",
          secondary: "Agents assigned to your machines and shared with you appear here.",
        };
  // A developer with no assigned agents keeps the page to Build; a TU-only user needs the empty state.
  const showAssignedSection = hasTU && (!hasTD || assignedRows.length > 0);
  // Section labels are redundant when only one list is on the page.
  const showSectionHeadings = hasTD && showAssignedSection;

  return (
    <>
      {isListReady ? (
        <div className="space-y-4 pb-6 pt-6">
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-4">
              <div>
                <div className="flex items-center gap-2">
                  <TableCNHeading heading={TABLE_HEADING} />
                </div>
                <p className="mt-[5px] text-[13px] text-muted-foreground">
                  {getAgentsPageSubtitle({
                    hasTD,
                    hasTU,
                    assignedCount: assignedRows.length,
                    buildCount: buildRows.length,
                    folderCount: folderSummaries.length,
                  })}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <ViewModeToggle view={view} onChange={setView} />
                {hasTD && !showArchived && <AgentsCreateButton />}
              </div>
            </div>
            <TableCNToolbar
              table={toolbarTable}
              searchPlaceholder={hasTD ? "Search agents and folders..." : "Search agents..."}
              withViewOptions={view === "table"}
            >
              {hasTD && (
                <CountToggle
                  Icon={ArchiveIcon}
                  label="Archived"
                  title={showArchived ? "Show active agents" : "Show archived agents"}
                  count={archivedCount}
                  pressed={showArchived}
                  onPressedChange={setShowArchived}
                />
              )}
              {hasTD && <TableCNSortMenu table={buildTable} />}
            </TableCNToolbar>
          </div>

          {hasTD && !isFoldersFailed && (
            <FolderShelf summaries={shelfSummaries} searchText={searchText} />
          )}

          {showAssignedSection && (
            <section
              aria-label={showSectionHeadings ? undefined : "Assigned agents"}
              aria-labelledby={showSectionHeadings ? "assigned-section-heading" : undefined}
              className={cn("space-y-2.5", showSectionHeadings && "border-t border-line pt-4")}
            >
              {showSectionHeadings && (
                <div className="flex min-h-7 items-center justify-between gap-3">
                  <h2
                    id="assigned-section-heading"
                    className="flex min-w-0 items-center gap-2 text-[13px] font-medium text-ink-2"
                  >
                    Assigned
                    <span className="text-[12px] tabular-nums text-muted-foreground">
                      {assignedTable.getFilteredRowModel().rows.length}
                    </span>
                  </h2>
                </div>
              )}
              <AgentsListView
                table={assignedTable}
                view={view}
                label="Assigned agents"
                showActions={false}
                showAccessLevel={false}
                showDragPreview={false}
                showPagination={false}
                emptyState={
                  <EmptyState
                    Icon={NewAgentIcon}
                    primaryMessage={assignedEmptyMessage.primary}
                    secondaryMessage={assignedEmptyMessage.secondary}
                    className="h-52"
                  />
                }
              />
            </section>
          )}

          {hasTD && (
            <section
              aria-label={showSectionHeadings ? undefined : "Build agents"}
              aria-labelledby={showSectionHeadings ? "build-section-heading" : undefined}
              className="space-y-2.5"
            >
              {showSectionHeadings && (
                <SectionHeading
                  id="build-section-heading"
                  title="Build"
                  count={buildTable.getFilteredRowModel().rows.length}
                  hint={getAgentsSectionHint({
                    isSearching,
                    isFiltered,
                    agentCount: buildAgents.length,
                  })}
                />
              )}
              <AgentsListView
                table={buildTable}
                view={view}
                folderById={chipFolderById}
                emptyState={
                  <EmptyState
                    Icon={NewAgentIcon}
                    primaryMessage={buildEmptyMessage.primary}
                    secondaryMessage={buildEmptyMessage.secondary}
                    className="h-52"
                  />
                }
              />
            </section>
          )}

          {hasTD && (
            <>
              {/* Resource Share Dialog */}
              <ResourceUserAccessDialog queryKey={FLOWS_QUERY_KEY} />
              <FolderDialogs summaries={folderSummaries} />
            </>
          )}
        </div>
      ) : view === "grid" ? (
        // Show grid skeleton while fetching the flows data
        <div className="space-y-4 pb-4 pt-[17px]">
          <FlowsGridSkeleton />
        </div>
      ) : (
        // Show data table skeleton while fetching the flows data
        <TableCNSkeleton columnCount={6} filterCount={6} withSearch className="py-5" />
      )}
    </>
  );
};
