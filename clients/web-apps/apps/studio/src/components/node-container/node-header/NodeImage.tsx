import { cn } from "@avplatform/ui/lib";

import {
  BUNDLED_ICON_DARK_BG_CLASS,
  isBundledAssetSrc,
  resolveAssetSrc,
} from "@/utils/resolve-asset-src.util";

interface NodeImageProps extends React.HTMLAttributes<HTMLImageElement> {
  src?: string;
  /** Padding for the dark-mode white backdrop on bundled icons, sized to match the rendered image. */
  backdropPaddingClassName?: string;
  /** Matches a circular node frame so the dark-mode white backdrop is circular too. */
  shape?: "square" | "circle";
}

export const NodeImage = ({
  className,
  src,
  backdropPaddingClassName = "dark:p-1",
  shape = "square",
  ...props
}: NodeImageProps) => {
  const basePath = import.meta.env.VITE_STUDIO_PATH.replace(/\/$/, "");
  const isBundled = isBundledAssetSrc(src);

  return (
    <img
      src={resolveAssetSrc(src, basePath)}
      className={cn(
        "h-7 w-7 opacity-80",
        isBundled && BUNDLED_ICON_DARK_BG_CLASS,
        isBundled && backdropPaddingClassName,
        isBundled && shape === "circle" && "dark:rounded-full",
        className,
      )}
      draggable={false}
      {...props}
    />
  );
};
