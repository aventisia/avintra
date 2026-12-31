import { cn } from "@avplatform/ui/lib";
import { WrenchIcon } from "@phosphor-icons/react";
import { useState } from "react";

import { getToolIcon } from "../constants/tool-icon-mapper.constant";
import { isValidIconUrl } from "../utils/tool-icon.util";

type ToolIconProps = {
  /** Tool name, used to resolve a mapped brand asset. */
  name?: string;
  /** User-supplied icon URL; takes precedence over any mapped brand asset. */
  iconUrl?: string;
  className?: string;
  /** Padding for the dark-mode white backdrop on a mapped brand asset, sized to match the rendered icon. */
  backdropPaddingClassName?: string;
  /** Draws the icon without the dark-mode white backdrop, for decorative watermarks. */
  isDecorative?: boolean;
};

/**
 * Renders a tool's icon with layered fallbacks: user-supplied icon URL, mapped brand asset, then the shared Wrench glyph.
 */
export const ToolIcon = ({
  name,
  iconUrl,
  className,
  backdropPaddingClassName = "dark:p-0.5",
  isDecorative = false,
}: ToolIconProps) => {
  const [hasError, setHasError] = useState(false);
  const basePath = import.meta.env.VITE_WORKSPACE_PATH?.replace(/\/$/, "") || "";
  const brandIcon = getToolIcon(name);
  const userIcon = isValidIconUrl(iconUrl) ? iconUrl?.trim() : undefined;

  if (userIcon && !hasError) {
    return (
      <img
        src={userIcon}
        alt={name}
        className={cn("shrink-0", className)}
        onError={() => setHasError(true)}
      />
    );
  }

  if (brandIcon && !hasError) {
    return (
      <img
        src={`${basePath}${brandIcon}`}
        alt={name}
        className={cn(
          "shrink-0",
          className,
          !isDecorative && ["dark:rounded-[3px] dark:bg-white", backdropPaddingClassName],
        )}
        onError={() => setHasError(true)}
      />
    );
  }

  return <WrenchIcon className={cn("shrink-0 text-ink-2", className)} aria-hidden="true" />;
};
