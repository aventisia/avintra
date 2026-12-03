import { cn } from "@avplatform/ui/lib";
import type { ImgHTMLAttributes } from "react";

import {
  DARK_ICON_VARIANT_PATHS,
  INVERT_IN_DARK_ICON_PATHS,
  getBrandIconUrl,
} from "./brand-icon.constant";

type BrandIconProps = Omit<ImgHTMLAttributes<HTMLImageElement>, "src"> & {
  iconPath: string;
};

/** Renders a brand logo from `public/`, using its dark variant or inverting it in dark mode. */
export const BrandIcon = ({ iconPath, alt = "", className, ...imgProps }: BrandIconProps) => {
  const darkVariantPath = DARK_ICON_VARIANT_PATHS[iconPath];

  if (darkVariantPath) {
    return (
      <>
        <img
          {...imgProps}
          src={getBrandIconUrl(iconPath)}
          alt={alt}
          loading="lazy"
          className={cn(className, "dark:hidden")}
        />
        <img
          {...imgProps}
          src={getBrandIconUrl(darkVariantPath)}
          alt={alt}
          loading="lazy"
          className={cn(className, "hidden dark:block")}
        />
      </>
    );
  }

  return (
    <img
      {...imgProps}
      src={getBrandIconUrl(iconPath)}
      alt={alt}
      className={cn(className, INVERT_IN_DARK_ICON_PATHS.has(iconPath) && "dark:invert")}
    />
  );
};
