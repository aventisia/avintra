import { BracketsCurlyIcon } from "@phosphor-icons/react";

type VoiceStageVariablesProps = {
  names: string[];
  emptyHint: string;
};

/** Placeholders one stage's fields use, so each stage shows only the variables it writes. */
export const VoiceStageVariables = ({ names, emptyHint }: VoiceStageVariablesProps) => (
  <div className="flex flex-wrap items-center gap-1.5">
    <span className="flex items-center gap-1 font-mono text-label uppercase text-muted-foreground">
      <BracketsCurlyIcon aria-hidden="true" className="size-3.5" />
      Variables
    </span>
    {names.length ? (
      names.map((name) => (
        <span
          key={name}
          className="rounded bg-sunken px-1.5 py-0.5 font-mono text-hint text-primary-text"
        >
          {`{{${name}}}`}
        </span>
      ))
    ) : (
      <span className="text-hint text-muted-foreground">{emptyHint}</span>
    )}
  </div>
);
