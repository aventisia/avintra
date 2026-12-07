import { cn } from "@avplatform/ui/lib";
import { MetaLine } from "@avplatform/ui/meta-line";
import { Popover, PopoverContent, PopoverTrigger } from "@avplatform/ui/popover";
import { CaretRightIcon } from "@phosphor-icons/react";
import { Link } from "react-router-dom";

import { pluralize } from "@/utils/pluralize.util";

import { getModelProviderRoute } from "../constants/model-providers-route.constant";
import { canonicalizeModelIds } from "../utils/model-id.util";
import { type ProviderCardEntry } from "../utils/provider-cards.util";
import { ProviderEnabledSwitch } from "./ProviderEnabledSwitch";
import { ProviderLogo } from "./ProviderLogo";
import { ProviderStatusLabel } from "./ProviderStatusLabel";

const SHOWN_CHIPS = 2;

const MODEL_CHIP_CLASS =
  "min-w-0 truncate rounded-sm bg-sunken px-1.5 py-0.5 text-[11.5px] text-ink-2 ring-1 ring-inset ring-line";

const EnabledModelChips = ({ modelIds, label }: { modelIds: string[]; label: string }) => {
  if (modelIds.length === 0) {
    return <span className="truncate text-[12px] text-muted-foreground">No models enabled</span>;
  }

  const hiddenCount = modelIds.length - SHOWN_CHIPS;
  return (
    <ul className="flex min-w-0 items-center gap-1.5">
      {modelIds.slice(0, SHOWN_CHIPS).map((modelId) => (
        <li key={modelId} className={cn(MODEL_CHIP_CLASS, "max-w-[9rem]")} title={modelId}>
          {modelId}
        </li>
      ))}
      {hiddenCount > 0 && (
        <li className="shrink-0">
          <Popover>
            <PopoverTrigger
              aria-label={`Show all ${modelIds.length} enabled ${label} models`}
              className="relative z-10 rounded-sm px-1.5 py-0.5 text-[11.5px] font-medium text-primary-text outline-none transition-colors hover:bg-hover focus-visible:ring-2 focus-visible:ring-focus"
            >
              +{hiddenCount}
            </PopoverTrigger>
            <PopoverContent align="start" className="w-72 p-2">
              <p className="px-1.5 pb-1.5 font-mono text-label uppercase text-muted-foreground">
                Enabled models
              </p>
              <ul className="max-h-64 space-y-0.5 overflow-y-auto">
                {modelIds.map((modelId) => (
                  <li key={modelId} className="truncate px-1.5 py-1 text-[12.5px] text-ink-2">
                    {modelId}
                  </li>
                ))}
              </ul>
            </PopoverContent>
          </Popover>
        </li>
      )}
    </ul>
  );
};

/**
 * One provider on the Models page. The whole card opens the provider's page; a set-up provider
 * also gets a switch that turns it on or off in place.
 */
export const ProviderCard = ({ provider, config }: ProviderCardEntry) => {
  const enabledModelIds = config
    ? canonicalizeModelIds(provider.value, config.enabledModelIds)
    : [];
  const isOff = Boolean(config?.isDisabled);
  const action = config ? "Configure" : "Set up";

  return (
    <article className="group relative flex flex-col rounded-md border border-line bg-surface transition-colors hover:border-line-strong">
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex items-start gap-3">
          <ProviderLogo provider={provider} isMuted={isOff} />
          <div className="min-w-0 flex-1">
            <h3 className="truncate text-[14px] font-semibold leading-5 text-ink">
              <Link
                to={getModelProviderRoute(provider.value)}
                aria-label={`${action} ${provider.label}`}
                className="outline-none after:absolute after:inset-0 after:rounded-md focus-visible:after:ring-2 focus-visible:after:ring-focus"
              >
                {provider.label}
              </Link>
            </h3>
            <MetaLine
              className="mt-0.5 text-[12px] text-muted-foreground"
              items={[
                <ProviderStatusLabel key="status" config={config} />,
                config && `${enabledModelIds.length} ${pluralize(enabledModelIds.length, "model")}`,
              ]}
            />
          </div>
          {config && <ProviderEnabledSwitch config={config} label={provider.label} />}
        </div>
        <p className="line-clamp-2 text-[12.5px] leading-[18px] text-ink-2">
          {provider.description}
        </p>
      </div>

      <div className="flex h-10 items-center gap-3 border-t border-line px-4">
        <div className={cn("min-w-0 flex-1", isOff && "opacity-60")}>
          {config ? (
            <EnabledModelChips modelIds={enabledModelIds} label={provider.label} />
          ) : (
            <span className="truncate text-[12px] text-muted-foreground">
              Add a credential to choose models
            </span>
          )}
        </div>
        <span
          aria-hidden="true"
          className="flex shrink-0 items-center gap-0.5 text-[12px] font-medium text-muted-foreground transition-colors group-hover:text-primary-text"
        >
          {action}
          <CaretRightIcon className="size-3" />
        </span>
      </div>
    </article>
  );
};
