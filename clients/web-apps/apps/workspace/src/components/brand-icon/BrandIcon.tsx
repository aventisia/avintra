import { cn } from "@avplatform/ui/lib";
import type { ImgHTMLAttributes } from "react";

import { getBrandIconUrl } from "./brand-icon.constant";

type BrandIconProps = Omit<ImgHTMLAttributes<HTMLImageElement>, "src"> & {
  iconPath: string;
};

/** Renders a brand logo from `public/` on a white background in dark mode, so it stays legible as drawn in both themes. */
export const BrandIcon = ({ iconPath, alt = "", className, ...imgProps }: BrandIconProps) => (
  <img
    {...imgProps}
    src={getBrandIconUrl(iconPath)}
    alt={alt}
    className={cn("shrink-0", className, "dark:rounded-[3px] dark:bg-white")}
  />
);
