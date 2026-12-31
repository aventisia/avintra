import { cn } from "@avplatform/ui/lib";

import NewAgentIcon from "@/components/NewAgentIcon";
import { MarkTile } from "@/components/folder/FolderMark";

type AgentsRootMarkProps = {
  size?: "xs" | "sm" | "md" | "lg" | "xl";
  className?: string;
};

/**
 * Tile for the top level of the Agents page, where agents outside any folder live.
 */
export const AgentsRootMark = ({ size = "md", className }: AgentsRootMarkProps) => (
  <MarkTile size={size} className={cn("bg-sunken text-muted-foreground ring-line", className)}>
    <NewAgentIcon />
  </MarkTile>
);
