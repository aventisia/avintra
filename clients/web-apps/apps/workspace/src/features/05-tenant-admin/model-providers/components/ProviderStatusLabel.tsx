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
};

/** The stored state of a provider: Enabled, Disabled, or Not set up, with a status dot. */
export const ProviderStatusLabel = ({ config }: ProviderStatusLabelProps) => {
  const status = getStatus(config);

  return (
    <span className={cn("whitespace-nowrap", status.className)}>
      <span
        aria-hidden="true"
        className={cn("mr-1.5 inline-block size-1.5 rounded-full align-middle", status.dot)}
      />
      {status.label}
    </span>
  );
};
