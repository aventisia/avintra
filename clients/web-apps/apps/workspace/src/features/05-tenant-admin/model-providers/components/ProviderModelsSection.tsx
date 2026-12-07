import { Checkbox, Skeleton } from "@avplatform/ui";
import { cn } from "@avplatform/ui/lib";
import {
  SEGMENTED_TABS_LIST_CLASS,
  SEGMENTED_TABS_TRIGGER_CLASS,
  Tabs,
  TabsList,
  TabsTrigger,
} from "@avplatform/ui/tabs";
import { Tooltip } from "@avplatform/ui/tooltip";
import { useMemo, useState } from "react";

import { LlmModelInfoDto } from "../dtos/llm-provider-v2-dto";
import {
  type ModelView,
  getShownSelection,
  listVisibleModels,
  orderPinnedFirst,
} from "../utils/model-list.util";
import { ProviderModelRow } from "./ProviderModelRow";
import { ProviderSearchInput } from "./ProviderSearchInput";

const SKELETON_ROWS = 6;

const ViewCount = ({ count }: { count: number }) => (
  <span className="rounded-sm bg-sunken px-1.5 py-px font-mono text-[11px] font-medium tabular-nums text-muted-foreground">
    {count}
  </span>
);

type EmptyMessageInput = { view: ModelView; search: string; catalogSize: number };

const getEmptyMessage = ({ view, search, catalogSize }: EmptyMessageInput) => {
  if (search.trim()) return "No models match your search.";
  if (view === "enabled") return "No models enabled yet. Pick them from All.";
  return catalogSize === 0 ? "This credential returned no models." : "No models to show.";
};

type ProviderModelsSectionProps = {
  providerModels: LlmModelInfoDto[];
  isLoading: boolean;
  loadError: string | null;
  enabledModelIds: string[];
  pinnedModelIds: string[];
  onSetModelsEnabled: (models: LlmModelInfoDto[], enable: boolean) => void;
};

/**
 * The model checklist of a provider page: All and Enabled views, search, a header checkbox that
 * enables or clears every shown model, and one checkbox per model. Enabled models are listed first
 * when the page opens and rows never move while checking.
 */
export const ProviderModelsSection = ({
  providerModels,
  isLoading,
  loadError,
  enabledModelIds,
  pinnedModelIds,
  onSetModelsEnabled,
}: ProviderModelsSectionProps) => {
  const [search, setSearch] = useState("");
  const [view, setView] = useState<ModelView>("all");

  const orderedModels = useMemo(
    () => orderPinnedFirst(providerModels, pinnedModelIds),
    [providerModels, pinnedModelIds],
  );
  const visibleModels = useMemo(
    () => listVisibleModels({ models: orderedModels, enabledModelIds, view, search }),
    [orderedModels, enabledModelIds, view, search],
  );
  const listedIds = useMemo(() => new Set(providerModels.map((m) => m.id)), [providerModels]);
  const enabledIds = useMemo(() => new Set(enabledModelIds), [enabledModelIds]);

  const selection = getShownSelection(visibleModels, enabledModelIds);
  const enabledShownCount = visibleModels.filter((m) => enabledIds.has(m.id)).length;
  const selectAllLabel =
    selection === "all" ? "Disable all shown models" : "Enable all shown models";

  return (
    <div>
      <div className="sticky top-0 z-10 bg-bg pt-1">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
          <Tabs value={view} onValueChange={(value) => setView(value as ModelView)}>
            <TabsList className={SEGMENTED_TABS_LIST_CLASS}>
              <TabsTrigger value="all" className={SEGMENTED_TABS_TRIGGER_CLASS}>
                All
                {!isLoading && <ViewCount count={providerModels.length} />}
              </TabsTrigger>
              <TabsTrigger value="enabled" className={SEGMENTED_TABS_TRIGGER_CLASS}>
                Enabled
                <ViewCount count={enabledModelIds.length} />
              </TabsTrigger>
            </TabsList>
          </Tabs>
          <ProviderSearchInput
            value={search}
            onChange={setSearch}
            label="Search models"
            placeholder="Search models or capabilities..."
          />
        </div>

        <div className="flex h-9 items-center gap-3 rounded-t-md border border-line bg-sunken px-3.5">
          <Tooltip content={selectAllLabel}>
            <Checkbox
              aria-label={selectAllLabel}
              disabled={isLoading || visibleModels.length === 0}
              checked={selection === "all" ? true : selection === "some" ? "indeterminate" : false}
              onCheckedChange={() => onSetModelsEnabled(visibleModels, selection !== "all")}
            />
          </Tooltip>
          <span className="font-mono text-label uppercase text-muted-foreground">Model</span>
          {!isLoading && visibleModels.length > 0 && (
            <span className="ml-auto text-[12px] tabular-nums text-muted-foreground">
              {enabledShownCount} of {visibleModels.length} enabled
            </span>
          )}
        </div>
      </div>

      <div className="overflow-hidden rounded-b-md border-x border-b border-line bg-surface">
        {isLoading ? (
          <ul aria-label="Loading models" className="divide-y divide-line">
            {Array.from({ length: SKELETON_ROWS }, (_, index) => (
              <li key={index} className="flex h-row items-center gap-3 px-3.5">
                <Skeleton className="size-4 rounded-sm" />
                <Skeleton className={cn("h-3.5", index % 2 ? "w-40" : "w-56")} />
                <Skeleton className="ml-auto h-5 w-14 rounded-full" />
              </li>
            ))}
          </ul>
        ) : visibleModels.length === 0 ? (
          <p
            role={loadError ? "alert" : undefined}
            className={cn(
              "px-4 py-10 text-center text-body-sm",
              loadError ? "font-medium text-bad" : "text-muted-foreground",
            )}
          >
            {loadError ?? getEmptyMessage({ view, search, catalogSize: providerModels.length })}
          </p>
        ) : (
          <ul className="divide-y divide-line">
            {visibleModels.map((model) => (
              <ProviderModelRow
                key={model.id}
                model={model}
                search={search}
                isEnabled={enabledIds.has(model.id)}
                isListed={listedIds.has(model.id)}
                onEnabledChange={(enable) => onSetModelsEnabled([model], enable)}
              />
            ))}
          </ul>
        )}
      </div>
    </div>
  );
};
