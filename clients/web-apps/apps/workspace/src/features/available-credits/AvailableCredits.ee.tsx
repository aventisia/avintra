import { LoadingSpinner } from "@avplatform/ui";
import { Tooltip } from "@avplatform/ui/tooltip";
import { formatCredits } from "@avplatform/ui/utils";
import { CoinsIcon } from "@phosphor-icons/react";

import { cn } from "@/ui/lib";

import { useFetchAvailableCredits } from "./useFetchAvailableCredits.ee";

const FULL_LABEL = "Credits left";
const SHORT_LABEL = "Credits";
const MAX_CREDITS_LENGTH_BESIDE_FULL_LABEL = 10;
const MAX_CREDITS_LENGTH_BESIDE_SHORT_LABEL = 12;

const getVisibleLabel = (creditsLength: number) => {
  if (creditsLength <= MAX_CREDITS_LENGTH_BESIDE_FULL_LABEL) return FULL_LABEL;
  if (creditsLength <= MAX_CREDITS_LENGTH_BESIDE_SHORT_LABEL) return SHORT_LABEL;
  return null;
};

/** Sidebar card with the tenant's available credits; longer values shorten, then hide, the label to fit. */
const AvailableCredits = () => {
  const { data, isLoading } = useFetchAvailableCredits();
  const availableCredits = data?.data?.availableCredits ?? 0;
  const formattedCredits = formatCredits(availableCredits);
  const visibleLabel = isLoading ? FULL_LABEL : getVisibleLabel(formattedCredits.length);

  return (
    <Tooltip content={FULL_LABEL} side="top">
      <div className="flex items-center gap-2 rounded-md border border-line p-2.5 text-[13px]">
        <CoinsIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
        <span className={cn(visibleLabel ? "shrink-0 whitespace-nowrap text-ink-2" : "sr-only")}>
          {visibleLabel ?? FULL_LABEL}
        </span>
        {isLoading ? (
          <LoadingSpinner className="ml-auto size-3 text-muted-foreground" />
        ) : (
          <b
            className={cn(
              "ml-auto min-w-0 break-all text-right font-mono font-medium tabular-nums text-ink",
              availableCredits < 0 && "text-bad",
            )}
          >
            {formattedCredits}
          </b>
        )}
      </div>
    </Tooltip>
  );
};

export { AvailableCredits };
