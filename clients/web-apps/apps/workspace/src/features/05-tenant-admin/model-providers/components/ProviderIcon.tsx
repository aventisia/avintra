import { BrandIcon } from "@/components/brand-icon/BrandIcon";

import {
  type ModelProviderDefinition,
  getProviderIconPath,
} from "../constants/model-provider-definitions";

type ProviderIconProps = {
  provider: ModelProviderDefinition;
};

export const ProviderIcon = ({ provider }: ProviderIconProps) => (
  <BrandIcon
    iconPath={getProviderIconPath(provider)}
    alt={provider.label}
    className="h-6 w-6 dark:p-[3px]"
  />
);
