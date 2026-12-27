import type { ReactNode } from "react";

import type { VoiceHistoryConfigSection } from "../voice-history-config.util";

/** One titled card of the call details. */
export const VoiceHistorySection = ({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) => (
  <section className="shrink-0 overflow-hidden rounded-lg border border-line bg-surface">
    <h4 className="border-b border-line bg-sunken px-4 py-2 text-body-sm font-semibold text-ink">
      {title}
    </h4>
    {children}
  </section>
);

/** A label with its value below it. */
export const VoiceHistoryFact = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="flex min-w-0 flex-col gap-0.5">
    <dt className="break-words text-xs text-muted-foreground">{label}</dt>
    <dd className="whitespace-pre-line break-words text-body-sm text-ink">{children}</dd>
  </div>
);

/** A card of short facts in as many columns as fit. */
export const VoiceHistoryFacts = ({ title, rows }: VoiceHistoryConfigSection) => (
  <VoiceHistorySection title={title}>
    <dl className="grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-x-6 gap-y-3 px-4 py-3">
      {rows.map((row) => (
        <VoiceHistoryFact key={row.label} label={row.label}>
          {row.value}
        </VoiceHistoryFact>
      ))}
    </dl>
  </VoiceHistorySection>
);
