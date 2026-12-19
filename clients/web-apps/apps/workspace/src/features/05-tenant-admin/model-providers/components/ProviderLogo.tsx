import { cn } from "@avplatform/ui/lib";

import { BrandIcon } from "@/components/brand-icon/BrandIcon";

import {
  type ModelProviderDefinition,
  getProviderIconPath,
} from "../constants/model-provider-definitions";

const SIZES = {
  md: { tile: "size-9 rounded-md bg-surface dark:bg-white", image: "size-5" },
  lg: { tile: "size-14 rounded-xl bg-popover dark:bg-white", image: "size-8" },
} as const;

type ProviderLogoProps = {
  provider: ModelProviderDefinition;
  size?: keyof typeof SIZES;
  /** Greys the logo out, for example while the provider is turned off. */
  isMuted?: boolean;
};

/** The provider's brand mark on a raised tile. */
export const ProviderLogo = ({ provider, size = "md", isMuted = false }: ProviderLogoProps) => (
  <span
    aria-hidden="true"
    className={cn("grid shrink-0 place-items-center shadow-sm ring-1 ring-line", SIZES[size].tile)}
  >
    <BrandIcon
      iconPath={getProviderIconPath(provider)}
      className={cn(SIZES[size].image, isMuted && "opacity-50 grayscale")}
    />
  </span>
);
