import { cn } from "@avplatform/ui/lib";
import { BracketsCurlyIcon } from "@phosphor-icons/react";

import { ChatIconButton } from "./ChatIconButton";

export type ChatKeepVariablesToggleProps = {
  value: boolean;
  onChange: (next: boolean) => void;
};

/** Composer button that keeps the variables of this chat's Python runs for the next run. */
export const ChatKeepVariablesToggle = ({ value, onChange }: ChatKeepVariablesToggleProps) => (
  <ChatIconButton
    label="Keep my variables"
    aria-pressed={value}
    onClick={() => onChange(!value)}
    className={cn(value && "bg-hover text-ink")}
  >
    <BracketsCurlyIcon weight={value ? "bold" : "regular"} />
  </ChatIconButton>
);
