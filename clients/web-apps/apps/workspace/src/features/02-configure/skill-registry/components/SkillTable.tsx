import { EmptyState } from "@avplatform/ui";
import { CrudCreateButton } from "@avplatform/ui/crud-dialog";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import {
  TableCNHeading,
  TableCNPagination,
  TableCNToolbar,
  useTableCN,
} from "@avplatform/ui/table-cn";
import { formatDate } from "@avplatform/ui/utils";
import { NavLink } from "react-router-dom";

import { QueryTabs } from "@/components/QueryTab";
import ResourceFlowAccessDialog from "@/features/resource-flow-access/components/resource-flow-access/ResourceFlowAccessDialog";
import ResourceUserAccessDialog from "@/features/resource-user-access/components/ResourceUserAccessDialog";
import { ResourceAccessTypeEnum } from "@/features/resource-user-access/enums/resource-access-type-enum";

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
import { ComponentTypeEnum } from "../enums/component-type.enum";
import { useFetchSkills } from "../hooks/useFetchSkills.hook";
import { useTableTab } from "../hooks/useTableTab.hook";
import { SkillTableColumns } from "./SkillTableColumns";
import { SkillTableSkeleton } from "./SkillTableSkeleton";
import { SkillRowActions } from "./skill-row-actions/SkillRowActions";

const PAGINATION_PROPS = {
  pageSizeOptions: SKILL_PAGE_SIZE_OPTIONS,
  rowLabels: { singular: "Skill", plural: "Skills" },
};

/**
 * Renders a list of skills.
 *
 * The space scope keeps the All/Library tabs: All manages personal and shared
 * custom skills, Library browses the effective catalog read-only. The tenant
 * scope keeps Tenant/Platform tabs partitioning tenant-added and
 * platform-provided rows, and curates tenant rows with the per-tenant toggle.
 * The platform scope curates global library skills. Reachability is scope-based
 * (sidebar), so this component carries no role branches.
 */
export const SkillTable = () => {
  const scope = useSkillScope();
  const heading = SCOPE_HEADINGS[scope];

  // Set the document title
  useDocumentTitle(heading);

  // Get the active view and the query key used to invalidate the skills list
  const { isLibraryView, activeTab, queryKey } = useTableTab();

  // Library creation lives on the scoped curation pages; the space scope only
  // creates personal custom skills from the All tab. The tenant scope creates
  // tenant rows, so the Platform tab (globals only) offers no Create button.
  const canCreate =
    scope === "platform" ||
    (scope === "tenant" && (activeTab ?? "tenant") !== "platform") ||
    (scope === "space" && !isLibraryView);

  // Fetch skills data
  const { data } = useFetchSkills();

  // Create a TableCN table; page, size, and sorting live in the URL
  const { table } = useTableCN({
    data: data?.data || [],
    columns: SkillTableColumns(),
    getRowId: (skill) => skill.id ?? "",
    initialState: SKILL_INITIAL_STATE,
    persistKey: `${TABLE_KEY}-${scope}`,
    searchColumns: ["name", "description"],
  });

  const detailsBasePath = SKILL_SCOPE_BASE_PATHS[scope];

  // Return the rendered card list.
  return (
    <>
      {data ? (
        <div className="space-y-4 pb-4 pt-[17px]">
          {/* Page heading and tabs */}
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
                <CrudCreateButton buttonText="Create skill" entity={SKILL_DIALOG_ENTITIES[scope]} />
              ) : null}
            </div>
          </div>
          {/* Search for the card list */}
          <TableCNToolbar
            table={table}
            searchPlaceholder="Search skills..."
            withViewOptions={false}
          />
          {/* TableCN with only rows and custom design */}
          {table.getRowModel().rows?.length > 0 ? (
            <div className="grid grid-cols-1 gap-3 rounded-lg border bg-surface px-2.5 py-3 sm:grid-cols-2 xl:grid-cols-3">
              {table.getRowModel().rows.map((row) => (
                // Carry the library tab into details so the back link returns
                // to the tab the row was opened from.
                <NavLink
                  key={row.id}
                  to={`${detailsBasePath}/${row.original.id}?skill=${row.getValue("name")}${
                    isLibraryView
                      ? `&${TABLE_TAB_QUERY_PARAM}=${
                          scope === "tenant" ? (activeTab ?? "tenant") : "platform"
                        }`
                      : ""
                  }`}
                >
                  <div className="flex flex-col cursor-pointer h-36 justify-between rounded-lg border bg-surface p-2.5 transition-colors hover:border-line-strong">
                    <div className="flex flex-1 flex-col">
                      <div className="flex justify-between items-center">
                        <div className="flex max-w-80 items-center gap-3">
                          <div className="w-auto truncate text-sm font-medium">
                            {row.getValue("name")}
                          </div>
                          {row.original.accessLevel !== ResourceAccessTypeEnum.Personal && (
                            <span className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm">
                              {row.original.accessLevel?.replace(/([A-Z])/g, " $1")}
                            </span>
                          )}
                          {row.original.isGlobal === true ? (
                            <span className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm">
                              Global
                            </span>
                          ) : row.original.type === ComponentTypeEnum.Platform ? (
                            <span className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm">
                              Tenant
                            </span>
                          ) : null}
                          {isLibraryView && row.original.isActive ? (
                            <span
                              aria-label="Enabled"
                              className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm"
                            >
                              Enabled
                            </span>
                          ) : null}
                          {row.original.isActive === false ? (
                            <span
                              aria-label="Disabled"
                              className="bg-sunken border border-line px-1 text-2xs leading-none h-[1.4rem] flex items-center justify-center text-ink-2 rounded-sm"
                            >
                              Disabled
                            </span>
                          ) : null}
                        </div>
                        {/* Action trigger */}
                        <SkillRowActions
                          rowId={row.original.id || ""}
                          accessLevel={row.original.accessLevel}
                          isTenantWideAccess={row.original.isTenantWideAccess || false}
                          isResourceAccessRestricted={
                            row.original.isResourceAccessRestricted || false
                          }
                          name={row.original.name}
                          isLibraryRow={isLibraryView}
                          isGlobal={row.original.isGlobal || false}
                          allowToggle={scope === "tenant"}
                          allowGlobalToggle={scope === "platform"}
                          detailsBasePath={detailsBasePath}
                          isEnabled={row.original.isActive ?? true}
                        />
                      </div>
                      <span className="text-xs text-muted-foreground line-clamp-3">
                        {row.getValue("description") as string}
                      </span>
                    </div>
                    <div className="border-t py-2.5 h-7 w-full">
                      <p className="text-xs text-muted-foreground">
                        Created on {formatDate(row.getValue("createdOn"))} ·{" "}
                        {row.original.fileCount
                          ? `${row.original.fileCount} file${row.original.fileCount === 1 ? "" : "s"}`
                          : "No files yet"}
                      </p>
                    </div>
                  </div>
                </NavLink>
              ))}
            </div>
          ) : (
            <EmptyState
              className="rounded-lg border bg-surface py-8"
              primaryMessage="No skill found"
              secondaryMessage={canCreate ? "Please add a new skill." : undefined}
            />
          )}
          {/* Card list pagination */}
          <TableCNPagination table={table} {...PAGINATION_PROPS} />

          {/* Resource Share Dialog component */}
          <ResourceUserAccessDialog queryKey={queryKey} allowInProd />

          <ResourceFlowAccessDialog queryKey={queryKey} />
        </div>
      ) : (
        // Show data table skeleton while fetching the skills data
        <SkillTableSkeleton />
      )}
    </>
  );
};
