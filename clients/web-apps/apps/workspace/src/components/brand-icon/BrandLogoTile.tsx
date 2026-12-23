import { cn } from "@avplatform/ui/lib";

import { BrandIcon } from "./BrandIcon";

const SIZES = {
  md: { tile: "size-9 rounded-md bg-surface dark:bg-white", image: "size-5" },
  lg: { tile: "size-14 rounded-xl bg-popover dark:bg-white", image: "size-8" },
} as const;

export type BrandLogoTileSize = keyof typeof SIZES;

type BrandLogoTileProps = {
  iconPath: string;
  size?: BrandLogoTileSize;
  /** Greys the logo out, for example while the provider is turned off. */
  isMuted?: boolean;
};

/** A brand logo on a raised tile. */
export const BrandLogoTile = ({ iconPath, size = "md", isMuted = false }: BrandLogoTileProps) => (
  <span
    aria-hidden="true"
    className={cn("grid shrink-0 place-items-center shadow-sm ring-1 ring-line", SIZES[size].tile)}
  >
    <BrandIcon
      iconPath={iconPath}
      className={cn(SIZES[size].image, isMuted && "opacity-50 grayscale")}
    />
  </span>
);
