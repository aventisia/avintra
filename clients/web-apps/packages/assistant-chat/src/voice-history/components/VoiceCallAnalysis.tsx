import { cn } from "@avplatform/ui/lib";
import type { ReactNode } from "react";

import type { VoiceHistoryAnalysis } from "../voice-history.type";

const FAILURE_LABELS: Record<string, string> = {
  no_conversation: "Not analyzed: there was not enough conversation.",
  redaction_failed: "Not analyzed: personal data in the transcript could not be hidden.",
};
const DEFAULT_FAILURE_LABEL = "Not analyzed: the analysis failed.";

const RESULT_LABELS: Record<string, { label: string; className?: string }> = {
  resolved: { label: "Resolved", className: "text-ok" },
  partly_resolved: { label: "Partly resolved", className: "text-warn" },
  not_resolved: { label: "Not resolved", className: "text-bad" },
  satisfied: { label: "Satisfied", className: "text-ok" },
  neutral: { label: "Neutral" },
  dissatisfied: { label: "Dissatisfied", className: "text-bad" },
  met: { label: "Met", className: "text-ok" },
  not_met: { label: "Not met", className: "text-bad" },
};

const Result = ({ value }: { value: string }) => {
  const { label, className } = RESULT_LABELS[value] ?? { label: "Unclear" };
  return <span className={cn("font-medium", className)}>{label}</span>;
};

const Entry = ({ label, children }: { label: string; children: ReactNode }) => (
  <div>
    <dt className="break-words text-2xs text-muted-foreground">{label}</dt>
    <dd className="whitespace-pre-line break-words text-body-sm text-ink">{children}</dd>
  </div>
);

const TextList = ({ items }: { items: string[] }) =>
  items.length ? (
    <ul className="list-disc pl-4">
      {items.map((item, index) => (
        <li key={index}>{item}</li>
      ))}
    </ul>
  ) : (
    "None"
  );

const Reason = ({ text }: { text?: string | null }) =>
  text ? <span className="block text-2xs text-muted-foreground">{text}</span> : null;

const AnalysisResults = ({ analysis }: { analysis: VoiceHistoryAnalysis }) => (
  <dl className="flex flex-col gap-2.5">
    {analysis.summary != null && <Entry label="Summary">{analysis.summary}</Entry>}
    {analysis.intent != null && <Entry label="Caller intent">{analysis.intent}</Entry>}
    {analysis.resolution != null && (
      <Entry label="Resolution">
        <Result value={analysis.resolution} />
      </Entry>
    )}
    {analysis.satisfaction != null && (
      <Entry label="Customer satisfaction">
        <Result value={analysis.satisfaction} />
        <Reason text={analysis.satisfactionReason} />
      </Entry>
    )}
    {analysis.followUps != null && (
      <Entry label="Follow-ups">
        <TextList items={analysis.followUps} />
      </Entry>
    )}
    {analysis.unansweredQuestions != null && (
      <Entry label="Unanswered questions">
        <TextList items={analysis.unansweredQuestions} />
      </Entry>
    )}
    {analysis.criteria?.map(({ name, result, reason }, index) => (
      <Entry key={`criterion-${index}`} label={name}>
        <Result value={result} />
        <Reason text={reason} />
      </Entry>
    ))}
    {analysis.fields?.map(({ name, value }, index) => (
      <Entry key={`field-${index}`} label={name}>
        {value ?? <span className="text-muted-foreground">Not mentioned</span>}
      </Entry>
    ))}
  </dl>
);

/** What the AI reported about the call, or why there is nothing to report. */
export const VoiceCallAnalysis = ({ analysis }: { analysis: VoiceHistoryAnalysis }) => {
  const inputTokens = analysis.inputTokens ?? 0;
  const outputTokens = analysis.outputTokens ?? 0;

  return (
    <section className="flex flex-col gap-1" aria-live="polite">
      <h4 className="text-label font-medium uppercase text-muted-foreground">Analysis</h4>
      {analysis.status === "pending" ? (
        <p className="text-body-sm text-muted-foreground">Analyzing…</p>
      ) : analysis.status === "completed" ? (
        <AnalysisResults analysis={analysis} />
      ) : (
        <p className="text-body-sm text-ink">
          {FAILURE_LABELS[analysis.reason ?? ""] ?? DEFAULT_FAILURE_LABEL}
        </p>
      )}
      {inputTokens + outputTokens > 0 && (
        <p className="pt-1 text-2xs tabular-nums text-muted-foreground">
          Analysis tokens: {inputTokens.toLocaleString()} in · {outputTokens.toLocaleString()} out
        </p>
      )}
    </section>
  );
};
