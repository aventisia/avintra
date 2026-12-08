import {
  TableCN,
  TableCNSkeleton,
  TableCNSortMenu,
  TableCNToolbar,
  useTableCN,
} from "@avplatform/ui/table-cn";
import { useMemo } from "react";

import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";
import { buildModelTableRows, getModelFilterOptions } from "../utils/model-table-row.util";
import { providerModelsColumns } from "./ProviderModelsColumns";

const MODELS_PAGE_SIZE = 100;

const MODELS_PAGINATION_PROPS = {
  pageSizeOptions: [10, 20, 30, 50, 100, 200, 500, 1000],
  rowLabels: { singular: "model", plural: "models" },
};

const MODEL_SEARCH_COLUMNS = ["id", "type", "modalities"];

type ProviderModelsSectionProps = {
  providerModels: LlmModelInfoDto[];
  isLoading: boolean;
  loadError: string | null;
  enabledModelIds: string[];
  pinnedModelIds: string[];
  onSetModelsEnabled: (models: LlmModelInfoDto[], enable: boolean) => void;
};

/**
 * The models table of a provider page: search, filters for status, type, and modalities, sorting,
 * paging, and a checkbox per model that enables it. Models enabled when the page opened are listed
 * first, and a row's click toggles it. A failed model load shows its message instead of the table,
 * or above it when enabled models are still listed.
 */
export const ProviderModelsSection = ({
  providerModels,
  isLoading,
  loadError,
  enabledModelIds,
  pinnedModelIds,
  onSetModelsEnabled,
}: ProviderModelsSectionProps) => {
  const rows = useMemo(
    () => buildModelTableRows({ models: providerModels, enabledModelIds, pinnedModelIds }),
    [providerModels, enabledModelIds, pinnedModelIds],
  );
  const filterOptions = useMemo(() => getModelFilterOptions(providerModels), [providerModels]);
  const columns = useMemo(
    () =>
      providerModelsColumns({
        typeOptions: filterOptions.types,
        modalityOptions: filterOptions.modalities,
        onSetModelsEnabled,
      }),
    [filterOptions, onSetModelsEnabled],
  );

  const { table } = useTableCN({
    data: rows,
    columns,
    getRowId: (row) => row.id,
    initialState: { pagination: { pageSize: MODELS_PAGE_SIZE, pageIndex: 0 } },
    searchColumns: MODEL_SEARCH_COLUMNS,
  });

  if (isLoading) {
    return (
      <TableCNSkeleton
        columnCount={8}
        filterCount={3}
        withSearch
        withViewOptions={false}
        rowCount={6}
      />
    );
  }

  const errorAlert = loadError && (
    <p
      role="alert"
      className="rounded-md border border-line bg-surface px-4 py-6 text-center text-body-sm font-medium text-bad"
    >
      {loadError}
    </p>
  );
  if (errorAlert && rows.length === 0) return errorAlert;

  const tableView = (
    <TableCN
      table={table}
      label="Models"
      paginationProps={MODELS_PAGINATION_PROPS}
      emptyMessage={
        providerModels.length === 0 && enabledModelIds.length === 0
          ? "This credential returned no models."
          : "No models match your search or filters."
      }
      getRowProps={(row) => ({
        className: "cursor-pointer",
        onClick: () => onSetModelsEnabled([row.original.model], !row.original.isEnabled),
      })}
    >
      <TableCNToolbar
        table={table}
        searchPlaceholder="Search models, types or modalities..."
        withViewOptions={false}
      >
        <span className="text-[12px] tabular-nums text-muted-foreground">
          {enabledModelIds.length} of {rows.length} enabled
        </span>
        <TableCNSortMenu table={table} />
      </TableCNToolbar>
    </TableCN>
  );

  if (!errorAlert) return tableView;

  return (
    <div className="space-y-3">
      {errorAlert}
      {tableView}
    </div>
  );
};
