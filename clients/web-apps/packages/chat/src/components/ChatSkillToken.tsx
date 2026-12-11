import { LightningIcon } from "@phosphor-icons/react";

/** A `/skill` token inside a sent user message, kept as a pill like OpenCode and Claude. */
export const ChatSkillToken = ({ name }: { name: string }) => (
  <span className="inline-flex max-w-40 items-center gap-1 rounded-md border border-line bg-fill px-1.5 py-0.5 align-baseline text-xs font-medium text-ink">
    <LightningIcon className="size-3 shrink-0 text-muted-foreground" />
    <span className="truncate">/{name}</span>
  </span>
);
