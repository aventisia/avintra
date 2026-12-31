import { EmptyState } from "@avplatform/ui";
import { CrudCreateButton } from "@avplatform/ui/crud-dialog";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import { toast } from "@avplatform/ui/sonner";
import {
  TableCNHeading,
  TableCNPagination,
  TableCNToolbar,
  useTableCN,
} from "@avplatform/ui/table-cn";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { QueryTabs } from "@/components/QueryTab";
import ResourceFlowAccessDialog from "@/features/resource-flow-access/components/resource-flow-access/ResourceFlowAccessDialog";
import ResourceUserAccessDialog from "@/features/resource-user-access/components/ResourceUserAccessDialog";

import {
  SCOPE_HEADINGS,
  SKILL_DIALOG_ENTITIES,
  SKILL_INITIAL_STATE,
  SKILL_PAGE_SIZE_OPTIONS,
  SKILL_SCOPE_BASE_PATHS,
  TABLE_KEY,
  TABLE_TAB_QUERY_PARAM,
  TABLE_VIEW_TABS,
  TENANT_VIEW_TABS,
} from "../constants";
import { useSkillScope } from "../contexts/skill-scope.context";
import { useCanMoveSkill } from "../hooks/useCanMoveSkill.hook";
import { useFetchSkillFolders } from "../hooks/useFetchSkillFolders.hook";
import { useFetchSkills } from "../hooks/useFetchSkills.hook";
import { useTableTab } from "../hooks/useTableTab.hook";
import {
  buildSkillFolderSummaries,
  filterSkillFolderSummaries,
  getVisibleSkillFolders,
  isSkillUnfiled,
} from "../utils/skill-folder.util";
import { getSkillListPath } from "../utils/skill-path.util";
import { SkillCard } from "./SkillCard";
import { SkillCreateButton } from "./SkillCreateButton";
import { SkillTableColumns } from "./SkillTableColumns";
import { SkillTableSkeleton } from "./SkillTableSkeleton";
import { SkillFolderDialogs } from "./skill-folder-dialogs/SkillFolderDialogs";
import { SkillFolderBreadcrumb } from "./skill-folder-page/SkillFolderBreadcrumb";
import { SkillFolderHero } from "./skill-folder-page/SkillFolderHero";
import { SkillFolderShelf } from "./skill-folder-shelf/SkillFolderShelf";

const PAGINATION_PROPS = {
  pageSizeOptions: SKILL_PAGE_SIZE_OPTIONS,
  rowLabels: { singular: "Skill", plural: "Skills" },
};

const FOLDER_NOT_FOUND_TOAST_ID = "skill-folder-not-found";

type SkillTableProps = {
  /** When set, lists the skills of that folder instead of the full page list. */
  folderId?: string;
};

/**
 * Renders a list of skills, and the skills of one folder when `folderId` is given.
 *
 * The space scope keeps the All/Library tabs: All manages personal and shared
 * custom skills, Library browses the effective catalog read-only. The tenant
 * scope keeps Tenant/Platform tabs partitioning tenant-added and
 * platform-provided rows, and curates tenant rows with the per-tenant toggle.
 * The platform scope curates global library skills. Reachability is scope-based
 * (sidebar), so this component carries no role branches.
 */
export const SkillTable = ({ folderId }: SkillTableProps = {}) => {
  const scope = useSkillScope();
  const heading = SCOPE_HEADINGS[scope];
  const navigate = useNavigate();

  const { isLibraryView, activeTab, queryKey } = useTableTab();
  const { data } = useFetchSkills();
  const { folders, isSuccess: isFoldersLoaded, isError: isFoldersFailed } = useFetchSkillFolders();
  const canMoveSkill = useCanMoveSkill();

  const [searchText, setSearchText] = useState("");
  const isFolderMode = Boolean(folderId);
  const isSearching = searchText.trim() !== "";

  const skills = useMemo(() => data?.data ?? [], [data]);
  const folderList = useMemo(() => folders ?? [], [folders]);
  const isFoldersReady = isFoldersLoaded || isFoldersFailed;

  const visibleFolders = useMemo(
    () => getVisibleSkillFolders(folderList, scope, activeTab),
    [folderList, scope, activeTab],
  );
  const visibleFolderIds = useMemo(
    () => new Set(visibleFolders.map((folder) => folder.id)),
    [visibleFolders],
  );
  const folderNameById = useMemo(
    () => new Map(visibleFolders.map((folder) => [folder.id, folder.name])),
    [visibleFolders],
  );
  const folderSummaries = useMemo(
    () => buildSkillFolderSummaries(folderList, skills, scope, isLibraryView, activeTab),
    [folderList, skills, scope, isLibraryView, activeTab],
  );

  const currentFolder = isFolderMode
    ? visibleFolders.find((folder) => folder.id === folderId)
    : undefined;
  const currentFolderSkillCount = isFolderMode
    ? skills.filter((skill) => skill.folderId === folderId).length
    : 0;
  const isFolderMissing = isFolderMode && !currentFolder && isFoldersReady && data !== undefined;

  useDocumentTitle(isFolderMode && currentFolder ? `${currentFolder.name} - ${heading}` : heading);

  useEffect(() => {
    if (!isFolderMissing) return;
    if (!isFoldersFailed) {
      toast.error("Folder not found", { id: FOLDER_NOT_FOUND_TOAST_ID });
    }
    navigate(getSkillListPath(scope, isLibraryView, activeTab), { replace: true });
  }, [isFolderMissing, isFoldersFailed, navigate, scope, isLibraryView, activeTab]);

  const folderSkills = useMemo(
    () => (isFolderMode ? skills.filter((skill) => skill.folderId === folderId) : skills),
    [isFolderMode, folderId, skills],
  );
  const unfiledSkills = useMemo(
    () => skills.filter((skill) => isSkillUnfiled(skill, visibleFolderIds)),
    [skills, visibleFolderIds],
  );

  const tableData = isFolderMode ? folderSkills : isSearching ? skills : unfiledSkills;

  const { table } = useTableCN({
    data: tableData,
    columns: SkillTableColumns(),
    getRowId: (skill) => skill.id ?? "",
    initialState: SKILL_INITIAL_STATE,
    persistKey: `${TABLE_KEY}-${scope}`,
    searchColumns: ["name", "description"],
    globalFilter: searchText,
    onGlobalFilterChange: setSearchText,
  });

  const canCreate =
    scope === "platform" ||
    (scope === "tenant" && (activeTab ?? "tenant") !== "platform") ||
    (scope === "space" && !isLibraryView);

  const canManageFolders =
    !isFolderMode &&
    (scope === "platform" || (scope === "tenant" && (activeTab ?? "tenant") !== "platform"));

  const canManageCurrentFolder =
    currentFolder !== undefined &&
    (scope === "platform"
      ? currentFolder.isGlobal
      : scope === "tenant" && (activeTab ?? "tenant") !== "platform"
        ? !currentFolder.isGlobal
        : false);

  const detailsBasePath = SKILL_SCOPE_BASE_PATHS[scope];
  const tabValue = isLibraryView
    ? scope === "tenant"
      ? (activeTab ?? "tenant")
      : "platform"
    : null;

  const displayedSummaries = isSearching
    ? filterSkillFolderSummaries(folderSummaries, searchText)
    : folderSummaries;

  const isReady = Boolean(data) && isFoldersReady;
  const rows = table.getRowModel().rows;

  // Return the rendered card list.
  return (
    <>
      {isReady ? (
        <div className="space-y-4 pb-4 pt-[17px]">
          {isFolderMode ? (
            <>
              <div className="flex items-center justify-between gap-4">
                <div className="flex min-w-0 items-center gap-2">
                  {currentFolder && <SkillFolderBreadcrumb folder={currentFolder} />}
                </div>
                <div className="flex items-center gap-2">
                  {canCreate ? <SkillCreateButton folderId={folderId} /> : null}
                </div>
              </div>
              {currentFolder && (
                <SkillFolderHero
                  folder={currentFolder}
                  visibleSkillCount={currentFolderSkillCount}
                  canManage={canManageCurrentFolder}
                />
              )}
            </>
          ) : (
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <TableCNHeading heading={heading} />
                {scope === "space" ? (
                  <QueryTabs tabs={TABLE_VIEW_TABS} key={TABLE_TAB_QUERY_PARAM} />
                ) : scope === "tenant" ? (
                  <QueryTabs tabs={TENANT_VIEW_TABS} key={TABLE_TAB_QUERY_PARAM} />
                ) : null}
              </div>
              <div className="flex items-center gap-2">
                {canCreate ? (
                  <CrudCreateButton
                    buttonText="Create skill"
                    entity={SKILL_DIALOG_ENTITIES[scope]}
                  />
                ) : null}
              </div>
            </div>
          )}

          {/* Search for the card list */}
          <TableCNToolbar
            table={table}
            searchPlaceholder={isFolderMode ? "Search skills..." : "Search skills and folders..."}
            withViewOptions={false}
          />

          {!isFolderMode && (
            <SkillFolderShelf
              summaries={displayedSummaries}
              searchText={searchText}
              canManageFolders={canManageFolders}
            />
          )}

          {/* TableCN with only rows and custom design */}
          {rows.length > 0 ? (
            <div className="grid grid-cols-1 gap-3 rounded-lg border bg-surface px-2.5 py-3 sm:grid-cols-2 xl:grid-cols-3">
              {rows.map((row) => {
                const folderName =
                  !isFolderMode && isSearching && row.original.folderId
                    ? (folderNameById.get(row.original.folderId) ?? null)
                    : null;
                return (
                  <SkillCard
                    key={row.id}
                    skill={row.original}
                    detailsBasePath={detailsBasePath}
                    isLibraryView={isLibraryView}
                    tabValue={tabValue}
                    folderName={folderName}
                    allowToggle={scope === "tenant"}
                    allowGlobalToggle={scope === "platform"}
                    canMove={canMoveSkill(row.original)}
                  />
                );
              })}
            </div>
          ) : isSearching || isFolderMode || displayedSummaries.length === 0 ? (
            <EmptyState
              className="rounded-lg border bg-surface py-8"
              primaryMessage="No skill found"
              secondaryMessage={
                isSearching
                  ? "Try adjusting your search."
                  : canCreate
                    ? "Please add a new skill."
                    : undefined
              }
            />
          ) : null}

          {/* Card list pagination */}
          <TableCNPagination table={table} {...PAGINATION_PROPS} />

          {/* Resource Share Dialog component */}
          <ResourceUserAccessDialog queryKey={queryKey} allowInProd />

          <ResourceFlowAccessDialog queryKey={queryKey} />

          <SkillFolderDialogs folders={folderList} />
        </div>
      ) : (
        // Show data table skeleton while fetching the skills data
        <SkillTableSkeleton />
      )}
    </>
  );
};
