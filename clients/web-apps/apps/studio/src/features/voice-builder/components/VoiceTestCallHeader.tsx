import { Badge } from "@avplatform/ui/badge";
import { PhoneIcon } from "@phosphor-icons/react";

/**
 * Header of the test call, shared by the setup placeholder, the ready panel, the live call, and
 * the review of an ended call: an eyebrow over a title, with the version, engine, and model badges.
 * Without a title it shows only the eyebrow, as a placeholder before setup starts. Compact folds
 * everything into one row, to leave the room to a transcript.
 */
export const VoiceTestCallHeader = ({
  title,
  isDraft,
  engineLabel,
  modelLabel,
  compact = false,
}: {
  compact?: boolean;
  title?: string;
  isDraft: boolean;
  engineLabel?: string;
  modelLabel?: string;
}) =>
  compact ? (
    <header className="flex shrink-0 items-center gap-2 border-b border-line px-4 py-2.5">
      <PhoneIcon
        aria-hidden="true"
        weight="bold"
        className="size-3.5 shrink-0 text-muted-foreground"
      />
      <h2 className="shrink-0 text-body-sm font-semibold text-ink">{title ?? "Test call"}</h2>
      <div className="flex min-w-0 flex-1 items-center justify-end gap-1.5">
        <Badge variant={isDraft ? "draft" : "outline"}>{isDraft ? "Draft" : "Published"}</Badge>
        {engineLabel && <Badge variant="outline">{engineLabel}</Badge>}
        {modelLabel && (
          <Badge variant="secondary" className="min-w-0" title={modelLabel}>
            <span className="truncate">{modelLabel}</span>
          </Badge>
        )}
      </div>
    </header>
  ) : (
    <header className="flex shrink-0 flex-col items-center gap-3 px-6 pt-7 text-center">
      <span className="inline-flex items-center gap-1.5 font-mono text-[12px] uppercase text-muted-foreground">
        <PhoneIcon aria-hidden="true" weight="bold" className="size-3" />
        Test call
      </span>
      {title && (
        <>
          <h2
            className="max-w-full truncate text-[22px] font-semibold leading-7 tracking-[-0.035em] text-ink"
            title={title}
          >
            {title}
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
        </>
      )}
    </header>
  );
