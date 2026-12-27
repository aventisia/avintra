import { Badge } from "@avplatform/ui/badge";

import type { VoiceHistoryAnalysis } from "../voice-history.type";
import { VoiceHistoryFact, VoiceHistorySection } from "./VoiceHistorySection";

const FAILURE_LABELS: Record<string, string> = {
  no_conversation: "Not analyzed: there was not enough conversation.",
  redaction_failed: "Not analyzed: personal data in the transcript could not be hidden.",
};
const DEFAULT_FAILURE_LABEL = "Not analyzed: the analysis failed.";

const VERDICTS: Record<string, { label: string; variant: "completed" | "review" | "failed" }> = {
  resolved: { label: "Resolved", variant: "completed" },
  partly_resolved: { label: "Partly resolved", variant: "review" },
  not_resolved: { label: "Not resolved", variant: "failed" },
  satisfied: { label: "Satisfied", variant: "completed" },
  dissatisfied: { label: "Dissatisfied", variant: "failed" },
  met: { label: "Met", variant: "completed" },
  not_met: { label: "Not met", variant: "failed" },
};

const Verdict = ({ value }: { value: string }) => {
  const { label, variant } = VERDICTS[value] ?? {
    label: value === "neutral" ? "Neutral" : "Unclear",
    variant: "queued" as const,
  };
  return <Badge variant={variant}>{label}</Badge>;
};

const Reason = ({ text }: { text?: string | null }) =>
  text ? <p className="pt-1 text-body-sm text-muted-foreground">{text}</p> : null;

const TextList = ({ items }: { items: string[] }) =>
  items.length ? (
    <ul className="list-disc space-y-1 pl-4">
      {items.map((item, index) => (
        <li key={index}>{item}</li>
      ))}
    </ul>
  ) : (
    "None"
  );

const AnalysisResults = ({ analysis }: { analysis: VoiceHistoryAnalysis }) => (
  <dl className="flex flex-col gap-4 px-4 py-3 empty:hidden">
    {analysis.summary != null && (
      <VoiceHistoryFact label="Summary">{analysis.summary}</VoiceHistoryFact>
    )}
    {analysis.intent != null && (
      <VoiceHistoryFact label="Caller intent">{analysis.intent}</VoiceHistoryFact>
    )}
    {(analysis.resolution != null || analysis.satisfaction != null) && (
      <div className="grid grid-cols-2 gap-6">
        {analysis.resolution != null && (
          <VoiceHistoryFact label="Resolution">
            <Verdict value={analysis.resolution} />
          </VoiceHistoryFact>
        )}
        {analysis.satisfaction != null && (
          <VoiceHistoryFact label="Customer satisfaction">
            <Verdict value={analysis.satisfaction} />
            <Reason text={analysis.satisfactionReason} />
          </VoiceHistoryFact>
        )}
      </div>
    )}
    {analysis.followUps != null && (
      <VoiceHistoryFact label="Follow-ups">
        <TextList items={analysis.followUps} />
      </VoiceHistoryFact>
    )}
    {analysis.unansweredQuestions != null && (
      <VoiceHistoryFact label="Unanswered questions">
        <TextList items={analysis.unansweredQuestions} />
      </VoiceHistoryFact>
    )}
  </dl>
);

/** What the AI reported about the call, or why there is nothing to report. */
export const VoiceCallAnalysis = ({ analysis }: { analysis: VoiceHistoryAnalysis }) => {
  const inputTokens = analysis.inputTokens ?? 0;
  const outputTokens = analysis.outputTokens ?? 0;
  const isCompleted = analysis.status === "completed";

  return (
    <div className="flex flex-col gap-3" aria-live="polite">
      <VoiceHistorySection title="Analysis">
        {isCompleted ? (
          <AnalysisResults analysis={analysis} />
        ) : (
          <p className="px-4 py-3 text-body-sm text-ink">
            {analysis.status === "pending"
              ? "Analyzing…"
              : (FAILURE_LABELS[analysis.reason ?? ""] ?? DEFAULT_FAILURE_LABEL)}
          </p>
        )}
        {inputTokens + outputTokens > 0 && (
          <p className="border-t border-line px-4 py-2 text-xs tabular-nums text-muted-foreground">
            Analyzed by {analysis.model || "a model that was not recorded"} ·{" "}
            {inputTokens.toLocaleString()} input tokens · {outputTokens.toLocaleString()} output
            tokens
          </p>
        )}
      </VoiceHistorySection>
      {isCompleted && analysis.criteria?.length ? (
        <VoiceHistorySection title="Success criteria">
          <ul className="divide-y divide-line px-4">
            {analysis.criteria.map(({ name, result, reason }, index) => (
              <li key={index} className="py-3">
                <div className="flex items-start justify-between gap-4">
                  <span className="min-w-0 break-words text-body-sm font-medium text-ink">
                    {name}
                  </span>
                  <Verdict value={result} />
                </div>
                <Reason text={reason} />
              </li>
            ))}
          </ul>
        </VoiceHistorySection>
      ) : null}
      {isCompleted && analysis.fields?.length ? (
        <VoiceHistorySection title="Custom fields">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 px-4 py-3">
            {analysis.fields.map(({ name, value }, index) => (
              <VoiceHistoryFact key={index} label={name}>
                {value ?? <span className="text-muted-foreground">Not mentioned</span>}
              </VoiceHistoryFact>
            ))}
          </dl>
        </VoiceHistorySection>
      ) : null}
    </div>
  );
};
