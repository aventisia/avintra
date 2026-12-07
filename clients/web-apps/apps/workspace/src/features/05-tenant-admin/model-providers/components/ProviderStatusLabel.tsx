import { cn } from "@avplatform/ui/lib";

import { TenantModelProviderDto } from "../dtos/model-provider-dto";

const STATUSES = {
  enabled: { label: "Enabled", className: "text-ok", dot: "bg-current" },
  disabled: { label: "Disabled", className: "text-muted-foreground", dot: "bg-current" },
  notSetUp: {
    label: "Not set up",
    className: "text-muted-foreground",
    dot: "border border-current bg-transparent",
  },
} as const;

const getStatus = (config?: TenantModelProviderDto) => {
  if (!config) return STATUSES.notSetUp;
  return config.isDisabled ? STATUSES.disabled : STATUSES.enabled;
};

type ProviderStatusLabelProps = {
  config?: TenantModelProviderDto;
  /** Draws the status as a tinted pill instead of plain text. */
  asPill?: boolean;
};

/** The stored state of a provider: Enabled, Disabled, or Not set up, with a status dot. */
export const ProviderStatusLabel = ({ config, asPill = false }: ProviderStatusLabelProps) => {
  const status = getStatus(config);
  const isEnabled = status === STATUSES.enabled;

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap",
        status.className,
        asPill && "rounded-full px-2 py-0.5 text-[11.5px] font-medium ring-1 ring-inset",
        asPill && (isEnabled ? "bg-ok/10 ring-ok/25" : "bg-sunken ring-line"),
      )}
    >
      <span aria-hidden="true" className={cn("size-1.5 shrink-0 rounded-full", status.dot)} />
      {status.label}
    </span>
  );
};
