import { BrandLogoTile, type BrandLogoTileSize } from "@/components/brand-icon/BrandLogoTile";

import {
  type ModelProviderDefinition,
  getProviderIconPath,
} from "../constants/model-provider-definitions";

type ProviderLogoProps = {
  provider: ModelProviderDefinition;
  size?: BrandLogoTileSize;
  /** Greys the logo out, for example while the provider is turned off. */
  isMuted?: boolean;
};

/** The provider's brand mark on a raised tile. */
export const ProviderLogo = ({ provider, size, isMuted }: ProviderLogoProps) => (
  <BrandLogoTile iconPath={getProviderIconPath(provider)} size={size} isMuted={isMuted} />
);
