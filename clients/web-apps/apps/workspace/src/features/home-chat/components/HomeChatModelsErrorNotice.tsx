import { ArrowClockwiseIcon, WarningCircleIcon } from "@phosphor-icons/react";

const NOTICE_CLASS = "inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-sm text-ink-2";

/** Composer notice for a model list that failed to load, with a retry. */
export const HomeChatModelsErrorNotice = ({ onRetry }: { onRetry: () => void }) => (
  <span className={NOTICE_CLASS}>
    <WarningCircleIcon className="size-3.5 shrink-0" />
    Couldn&apos;t load models.
    <button
      type="button"
      onClick={onRetry}
      className="inline-flex items-center gap-1 font-medium text-primary transition-colors hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
    >
      <ArrowClockwiseIcon className="size-3.5 shrink-0" />
      Retry
    </button>
  </span>
);
