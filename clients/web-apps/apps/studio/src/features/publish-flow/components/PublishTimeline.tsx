import { cn } from "@avplatform/ui/lib";
import { CheckCircleIcon, CircleIcon, CircleNotchIcon, XCircleIcon } from "@phosphor-icons/react";

import type { PublishStepState, PublishTimelineStep } from "../types/publish-timeline.type";

const STEP_ICONS = {
  pending: CircleIcon,
  running: CircleNotchIcon,
  passed: CheckCircleIcon,
  failed: XCircleIcon,
} as const;

const ICON_CLASSES: Record<PublishStepState, string> = {
  pending: "text-muted-foreground",
  running: "animate-spin text-primary",
  passed: "text-ok",
  failed: "text-bad",
};

const LABEL_CLASSES: Record<PublishStepState, string> = {
  pending: "text-muted-foreground",
  running: "font-medium text-ink-2",
  passed: "text-ink-2",
  failed: "font-medium text-bad",
};

type PublishTimelineProps = {
  steps: PublishTimelineStep[];
};

/**
 * Publish stepper: one row per phase, with the failure message under the phase that failed.
 */
export const PublishTimeline = ({ steps }: PublishTimelineProps) => (
  <ol aria-live="polite" className="space-y-3">
    {steps.map((step) => {
      const StepIcon = STEP_ICONS[step.state];

      return (
        <li
          key={step.key}
          aria-current={step.state === "running" ? "step" : undefined}
          className="flex items-start gap-2.5"
        >
          <StepIcon
            aria-hidden
            className={cn("mt-0.5 size-4 shrink-0", ICON_CLASSES[step.state])}
          />
          <div className="min-w-0">
            <p className={cn("text-[13px] leading-5", LABEL_CLASSES[step.state])}>{step.label}</p>
            {step.state === "failed" && step.message && (
              <p className="mt-0.5 text-[12px] leading-5 text-bad">{step.message}</p>
            )}
          </div>
        </li>
      );
    })}
  </ol>
);
