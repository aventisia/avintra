import { CountToggle } from "@avplatform/ui/count-toggle";
import { CrudCreateButton } from "@avplatform/ui/crud-dialog";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import {
  TableCN,
  TableCNHeading,
  TableCNSkeleton,
  TableCNToolbar,
  useTableCN,
} from "@avplatform/ui/table-cn";
import { ArchiveIcon } from "@phosphor-icons/react";
import { useMemo } from "react";

import {
  TABLE_HEADING,
  TABLE_KEY,
  TENANTS_INITIAL_STATE,
  TENANTS_PAGE_SIZE_OPTIONS,
} from "../constants";
import { TenantsTableDto } from "../dtos/tenants-table-dto.ee";
import { TenantArchiveStatusEnum } from "../enums/tenant-archive-status.enum.ee";
import { useFetchTenants } from "../hooks/useFetchTenants.ee";
import { useShowArchived } from "../hooks/useShowArchived.hook.ee";
import { DateRangeFilter } from "./DateRangeFilter.ee";
import { PlanFilter } from "./PlanFilter.ee";
import { SATenantStats } from "./SATenantStats.ee";
import { TenantsBulkActions } from "./TenantsBulkActions.ee";
import { tenantsTableColumns } from "./TenantsTableColumns.ee";

const PAGINATION_PROPS = {
  pageSizeOptions: TENANTS_PAGE_SIZE_OPTIONS,
};

const isArchivedOrDeleted = (tenant: TenantsTableDto) =>
  tenant.archiveStatus === TenantArchiveStatusEnum.Archived ||
  tenant.archiveStatus === TenantArchiveStatusEnum.Deleted;

/**
 * Renders a table of tenants.
 *
 * @returns The rendered TenantsTable component.
 */
export const TenantsTable = () => {
  // Set the document title to "Tenants".
  useDocumentTitle("Tenants");

  // Fetch tenants data
  const { data } = useFetchTenants();

  const { showArchived, setShowArchived } = useShowArchived();

  const tenants = useMemo(() => data?.data ?? [], [data]);

  const archivedCount = useMemo(() => tenants.filter(isArchivedOrDeleted).length, [tenants]);

  const visibleTenants = useMemo(
    () => tenants.filter((tenant) => isArchivedOrDeleted(tenant) === showArchived),
    [tenants, showArchived],
  );

  const statsTenants = useMemo(
    () => tenants.filter((tenant) => tenant.archiveStatus !== TenantArchiveStatusEnum.Deleted),
    [tenants],
  );

  // Create a TableCN table; page, size, and sorting live in the URL
  const { table } = useTableCN({
    data: visibleTenants,
    columns: tenantsTableColumns,
    getRowId: (row) => row.id ?? "",
    initialState: TENANTS_INITIAL_STATE,
    persistKey: TABLE_KEY,
    searchColumns: ["name"],
  });

  // Return the rendered TableCN component.
  return (
    <>
      {data ? (
        <div className="space-y-4 pb-4 pt-[17px]">
          {/* Table toolbar */}
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <TableCNHeading heading={TABLE_HEADING} />
            </div>

            <div className="flex items-center gap-2">
              <CrudCreateButton entity="tenant" />
            </div>
          </div>

          {/* Data table with its search, filters, stats, footer and bulk actions */}
          <TableCN
            table={table}
            label={TABLE_HEADING}
            paginationProps={PAGINATION_PROPS}
            actionBar={<TenantsBulkActions table={table} />}
          >
            <TableCNToolbar table={table} searchPlaceholder="Search tenants...">
              <CountToggle
                Icon={ArchiveIcon}
                label="Archived"
                title={showArchived ? "Show active tenants" : "Show archived tenants"}
                count={archivedCount}
                pressed={showArchived}
                onPressedChange={setShowArchived}
              />
            </TableCNToolbar>
            <div className="flex items-center gap-2">
              <DateRangeFilter />
              <PlanFilter
                table={table}
                data={visibleTenants}
                columnId="activePlan"
                defaultAllPlans={showArchived}
              />
            </div>
            <SATenantStats data={statsTenants} />
          </TableCN>
        </div>
      ) : (
        // Show the table skeleton while fetching the tenants data
        <TableCNSkeleton columnCount={8} filterCount={2} withSearch />
      )}
    </>
  );
};
