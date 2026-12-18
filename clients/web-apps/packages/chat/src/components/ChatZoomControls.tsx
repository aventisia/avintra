import { Tooltip } from "@avplatform/ui/tooltip";
import { MagnifyingGlassMinusIcon, MagnifyingGlassPlusIcon } from "@phosphor-icons/react";

import { DEFAULT_ZOOM_INDEX, ZOOM_LEVELS } from "../constants/zoom.constant";
import { ChatIconButton } from "./ChatIconButton";

export type ChatZoomControlsProps = {
  /** The current level's position in `ZOOM_LEVELS`. */
  zoomIndex: number;
  onZoomIndexChange: (zoomIndex: number) => void;
};

/** Zoom out, the current zoom (click to reset) and zoom in, shared by every file preview. */
export const ChatZoomControls = ({ zoomIndex, onZoomIndexChange }: ChatZoomControlsProps) => (
  <div className="flex items-center">
    <ChatIconButton
      label="Zoom out"
      disabled={zoomIndex === 0}
      onClick={() => onZoomIndexChange(zoomIndex - 1)}
    >
      <MagnifyingGlassMinusIcon />
    </ChatIconButton>
    <Tooltip content="Reset zoom" side="bottom">
      <button
        type="button"
        aria-label="Reset zoom"
        onClick={() => onZoomIndexChange(DEFAULT_ZOOM_INDEX)}
        className="h-8 min-w-11 rounded-lg px-1 text-xs tabular-nums text-muted-foreground transition-colors hover:bg-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
      >
        {Math.round(ZOOM_LEVELS[zoomIndex]! * 100)}%
      </button>
    </Tooltip>
    <ChatIconButton
      label="Zoom in"
      disabled={zoomIndex === ZOOM_LEVELS.length - 1}
      onClick={() => onZoomIndexChange(zoomIndex + 1)}
    >
      <MagnifyingGlassPlusIcon />
    </ChatIconButton>
  </div>
);
