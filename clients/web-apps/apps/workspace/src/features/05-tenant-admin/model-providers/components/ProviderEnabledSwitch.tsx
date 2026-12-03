import { Switch } from "@avplatform/ui";

import { TenantModelProviderDto } from "../dtos/model-provider-dto";
import { useSetModelProviderDisabled } from "../hooks/useSetModelProviderDisabled.hook";

type ProviderEnabledSwitchProps = {
  config: TenantModelProviderDto;
  label: string;
};

/**
 * Switch on a configured provider card that turns the provider on or off without opening the dialog.
 */
export const ProviderEnabledSwitch = ({ config, label }: ProviderEnabledSwitchProps) => {
  const { mutate, isPending } = useSetModelProviderDisabled(config);

  return (
    <Switch
      size="sm"
      className="ml-auto aria-disabled:cursor-not-allowed aria-disabled:opacity-60"
      aria-label={`${label} provider enabled`}
      aria-disabled={isPending}
      checked={!config.isDisabled}
      onCheckedChange={(checked) => {
        if (!isPending) mutate(!checked);
      }}
    />
  );
};
