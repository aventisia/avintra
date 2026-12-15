import { Badge } from "@avplatform/ui/badge";
import { PhoneIcon } from "@phosphor-icons/react";

/** Header of a live test call: the agent's name over the version, engine, and model it runs. */
export const VoiceTestCallHeader = ({
  agentName,
  isDraft,
  engineLabel,
  modelLabel,
}: {
  agentName: string;
  isDraft: boolean;
  engineLabel?: string;
  modelLabel?: string;
}) => (
  <header className="flex shrink-0 flex-col items-center gap-3 px-6 pt-7 text-center">
    <span className="inline-flex items-center gap-1.5 font-mono text-[12px] uppercase text-muted-foreground">
      <PhoneIcon aria-hidden="true" weight="bold" className="size-3" />
      Test call
    </span>
    <h2
      className="max-w-full truncate text-[22px] font-semibold leading-7 tracking-[-0.035em] text-ink"
      title={agentName}
    >
      {agentName}
    </h2>
    <div className="flex max-w-full flex-wrap items-center justify-center gap-1.5">
      <Badge variant={isDraft ? "draft" : "outline"}>{isDraft ? "Draft" : "Published"}</Badge>
      {engineLabel && <Badge variant="outline">{engineLabel}</Badge>}
      {modelLabel && (
        <Badge variant="secondary" className="max-w-full" title={modelLabel}>
          <span className="truncate">{modelLabel}</span>
        </Badge>
      )}
    </div>
  </header>
);
