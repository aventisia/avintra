import { useMemo } from "react";

import { useFetchAssignedAgents } from "@/features/04-assist/my-agents";

import { AgentRow } from "../types/agent-row.type";
import { filterArchivedAgents } from "../utils/agents-list-items.util";
import { buildAssignedRows } from "../utils/assigned-agent-rows.util";
import { useAgentRoles } from "./useAgentRoles.hook";
import { useFetchFlows } from "./useFetchFlows";
import { useFetchFolders } from "./useFetchFolders.hook";

/**
 * Rows of the Agents page in two separate sets: the Build agents a developer manages and the
 * assigned or shared versions a TU holder runs. Folder pages read only the Build set.
 */
export const useAgentRows = (showArchived: boolean, includeAssigned = true) => {
  const { hasTD, hasTU } = useAgentRoles();
  const { data, isLoading: isFlowsLoading } = useFetchFlows({ enabled: hasTD });
  const foldersQuery = useFetchFolders({ enabled: hasTD });
  const assigned = useFetchAssignedAgents(hasTU && includeAssigned);

  const allBuildRows = useMemo<AgentRow[]>(() => data?.data ?? [], [data]);
  const buildRows = useMemo(
    () => filterArchivedAgents(allBuildRows, showArchived) ?? [],
    [allBuildRows, showArchived],
  );
  const assignedRows = useMemo(
    () =>
      includeAssigned
        ? buildAssignedRows({
            assignedAgents: assigned.assignedAgents,
            sharedChatAgents: assigned.sharedChatAgents,
          })
        : [],
    [includeAssigned, assigned.assignedAgents, assigned.sharedChatAgents],
  );

  const isListReady = hasTD
    ? Boolean(data?.data) &&
      !isFlowsLoading &&
      (foldersQuery.isSuccess || foldersQuery.isError) &&
      !assigned.isLoading
    : !assigned.isLoading;

  return {
    allBuildRows,
    buildRows,
    assignedRows,
    folders: foldersQuery.folders ?? [],
    isFoldersLoaded: foldersQuery.isSuccess,
    isFoldersFailed: foldersQuery.isError,
    isListReady,
  };
};
