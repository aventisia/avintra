export type PublishStepState = "pending" | "running" | "passed" | "failed";

export type PublishTimelineStep = {
  key: string;
  label: string;
  state: PublishStepState;
  message?: string;
};
