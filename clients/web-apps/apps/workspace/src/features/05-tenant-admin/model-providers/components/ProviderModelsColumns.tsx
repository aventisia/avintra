import { Checkbox } from "@avplatform/ui";
import { Badge } from "@avplatform/ui/badge";
import { HighlightedText } from "@avplatform/ui/highlighted-text";
import { cn } from "@avplatform/ui/lib";
import { TableCNColumnHeader, type TableCNFilterOption } from "@avplatform/ui/table-cn";
import { Tooltip } from "@avplatform/ui/tooltip";
import { type ColumnDef, type HeaderContext } from "@tanstack/react-table";

import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";
import { getShownSelection } from "../utils/model-list.util";
import {
  type ModelTableRow,
  formatPricePerMillion,
  formatTokenCount,
} from "../utils/model-table-row.util";
import { ModelModalityIcons } from "./ModelModalityIcons";

const EMPTY_VALUE = <span className="text-muted-foreground">—</span>;

const NUMBER_CELL_CLASS = "font-mono text-[12.5px] tabular-nums text-ink-2";

const STATUS_OPTIONS: TableCNFilterOption[] = [
  { label: "Enabled", value: "enabled" },
  { label: "Not enabled", value: "disabled" },
];

const renderHeader =
  (label: string) =>
  ({ column }: HeaderContext<ModelTableRow, unknown>) => (
    <TableCNColumnHeader column={column} label={label} />
  );

type ProviderModelsColumnsOptions = {
  typeOptions: TableCNFilterOption[];
  modalityOptions: TableCNFilterOption[];
  onSetModelsEnabled: (models: LlmModelInfoDto[], enable: boolean) => void;
};

/**
 * Columns of a provider's model table: the enabled checkbox (its header enables or clears every
 * model the filters leave), the model id, and what the catalog says about each model. Status,
 * type, and modalities get toolbar filters.
 */
export const providerModelsColumns = ({
  typeOptions,
  modalityOptions,
  onSetModelsEnabled,
}: ProviderModelsColumnsOptions): ColumnDef<ModelTableRow>[] => [
  {
    id: "status",
    accessorFn: (row) => (row.isEnabled ? "enabled" : "disabled"),
    size: 40,
    meta: {
      label: "Status",
      variant: "multiSelect",
      options: STATUS_OPTIONS,
      headerClassName: "pr-0",
      cellClassName: "pr-0",
    },
    header: ({ table }) => {
      const shownRows = table.getFilteredRowModel().rows.map((row) => row.original);
      const selection = getShownSelection(shownRows);
      const label = selection === "all" ? "Disable all shown models" : "Enable all shown models";

      return (
        <Tooltip content={label}>
          <Checkbox
            aria-label={label}
            disabled={shownRows.length === 0}
            checked={selection === "all" ? true : selection === "some" ? "indeterminate" : false}
            onCheckedChange={() =>
              onSetModelsEnabled(
                shownRows.map((row) => row.model),
                selection !== "all",
              )
            }
          />
        </Tooltip>
      );
    },
    cell: ({ row }) => (
      <Checkbox
        aria-label={`Enable ${row.original.id}`}
        checked={row.original.isEnabled}
        onClick={(event) => event.stopPropagation()}
        onCheckedChange={(checked) => onSetModelsEnabled([row.original.model], checked === true)}
      />
    ),
  },
  {
    accessorKey: "id",
    meta: { label: "Model" },
    header: renderHeader("Model"),
    cell: ({ row, table }) => (
      <span className="flex min-w-0 items-center gap-2">
        <span
          className={cn(
            "truncate text-[13px]",
            row.original.isEnabled ? "font-medium text-ink" : "text-ink-2",
          )}
        >
          <HighlightedText
            text={row.original.id}
            query={String(table.getState().globalFilter ?? "").trim()}
          />
        </span>
        {!row.original.isListed && (
          <Tooltip content="The provider no longer lists this model. Clear it to stop using it.">
            <span className="inline-flex shrink-0">
              <Badge variant="draft">Not listed</Badge>
            </span>
          </Tooltip>
        )}
      </span>
    ),
  },
  {
    id: "price",
    accessorFn: (row) => row.inputPricePerMillion,
    sortUndefined: "last",
    meta: { label: "Price per 1M tokens" },
    header: renderHeader("Price per 1M tokens"),
    cell: ({ row }) => {
      const { inputPricePerMillion, outputPricePerMillion } = row.original;
      if (inputPricePerMillion === undefined && outputPricePerMillion === undefined) {
        return EMPTY_VALUE;
      }
      return (
        <span className={NUMBER_CELL_CLASS}>
          {inputPricePerMillion === undefined ? "—" : formatPricePerMillion(inputPricePerMillion)}
          <span className="text-muted-foreground"> in · </span>
          {outputPricePerMillion === undefined ? "—" : formatPricePerMillion(outputPricePerMillion)}
          <span className="text-muted-foreground"> out</span>
        </span>
      );
    },
  },
  {
    id: "cachePrice",
    accessorFn: (row) => row.cacheReadPricePerMillion,
    sortUndefined: "last",
    meta: { label: "Cached price per 1M tokens" },
    header: renderHeader("Cached price per 1M tokens"),
    cell: ({ row }) => {
      const { cacheReadPricePerMillion, cacheWritePricePerMillion } = row.original;
      if (cacheReadPricePerMillion === undefined && cacheWritePricePerMillion === undefined) {
        return EMPTY_VALUE;
      }
      return (
        <span className={NUMBER_CELL_CLASS}>
          {cacheReadPricePerMillion === undefined
            ? "—"
            : formatPricePerMillion(cacheReadPricePerMillion)}
          <span className="text-muted-foreground"> read · </span>
          {cacheWritePricePerMillion === undefined
            ? "—"
            : formatPricePerMillion(cacheWritePricePerMillion)}
          <span className="text-muted-foreground"> write</span>
        </span>
      );
    },
  },
  {
    id: "type",
    accessorFn: (row) => row.capabilityLabel ?? "",
    meta: { label: "Type", variant: "multiSelect", options: typeOptions },
    header: renderHeader("Type"),
    cell: ({ row }) =>
      row.original.capabilityLabel ? (
        <Badge variant="secondary">{row.original.capabilityLabel}</Badge>
      ) : (
        EMPTY_VALUE
      ),
  },
  {
    id: "modalities",
    accessorFn: (row) => row.modalities,
    getUniqueValues: (row) => row.modalities,
    enableSorting: false,
    meta: { label: "Modalities", variant: "multiSelect", options: modalityOptions },
    header: renderHeader("Modalities"),
    cell: ({ row }) =>
      row.original.modalities.length > 0 ? (
        <ModelModalityIcons modalities={row.original.modalities} />
      ) : (
        EMPTY_VALUE
      ),
  },
  {
    accessorKey: "contextWindow",
    sortUndefined: "last",
    meta: { label: "Context" },
    header: renderHeader("Context"),
    cell: ({ row }) =>
      row.original.contextWindow === undefined ? (
        EMPTY_VALUE
      ) : (
        <span className={NUMBER_CELL_CLASS} title={`${row.original.contextWindow} tokens`}>
          {formatTokenCount(row.original.contextWindow)}
        </span>
      ),
  },
  {
    accessorKey: "maxOutputTokens",
    sortUndefined: "last",
    meta: { label: "Max output" },
    header: renderHeader("Max output"),
    cell: ({ row }) =>
      row.original.maxOutputTokens === undefined ? (
        EMPTY_VALUE
      ) : (
        <span className={NUMBER_CELL_CLASS} title={`${row.original.maxOutputTokens} tokens`}>
          {formatTokenCount(row.original.maxOutputTokens)}
        </span>
      ),
  },
];
