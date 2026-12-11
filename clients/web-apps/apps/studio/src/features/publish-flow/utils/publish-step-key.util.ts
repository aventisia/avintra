export const getPublishStepKey = (phase: string, group?: string | null) =>
  `${phase}:${group ?? ""}`;
