import { PUBLISH_STEPS } from "../constants/publish-timeline.constant";
import type { PublishProgressDto } from "../dtos/publish-progress.dto";
import type { PublishStepState, PublishTimelineStep } from "../types/publish-timeline.type";
import { getPublishStepKey } from "./publish-step-key.util";

const LOCAL_STEPS: PublishTimelineStep[] = [
  { key: "save", label: "Save flow", state: "passed" },
  { key: "validate", label: "Validate graph", state: "passed" },
];

const PLAN_STEP_KEY = getPublishStepKey("plan");
const ALWAYS_VISIBLE_STEP_KEYS = new Set([
  getPublishStepKey("collect"),
  getPublishStepKey("finalize"),
]);

/**
 * The backend reports which resource groups this flow references; groups it does not use are
 * never checked and must not appear as pending steps. The list rides on every phase event, so a
 * lost plan event still resolves it from the first phase that arrived. No list anywhere means the
 * channel was down: every step stays visible before success so a failure cannot hide, and a
 * success shows only the phases that were actually observed.
 */
const getPlannedStepKeys = (events: Record<string, PublishProgressDto>) => {
  const groups =
    events[PLAN_STEP_KEY]?.groups ??
    Object.values(events).find((progressEvent) => progressEvent.groups)?.groups;
  if (!groups) return null;

  return new Set([
    getPublishStepKey("collect"),
    getPublishStepKey("finalize"),
    ...groups.flatMap((group) => [
      getPublishStepKey("dev-access", group),
      getPublishStepKey("clone", group),
      getPublishStepKey("prod-access", group),
    ]),
  ]);
};

export const buildPublishTimeline = (
  events: Record<string, PublishProgressDto>,
  options: { isPublished: boolean },
): PublishTimelineStep[] => {
  const plannedStepKeys = getPlannedStepKeys(events);

  // Events are sent in order, so a reported step proves every phase before it passed. This also
  // fills the first steps when the subscription connected just after publish started.
  const lastReportedIndex = PUBLISH_STEPS.reduce(
    (last, step, index) => (events[step.key] ? index : last),
    -1,
  );

  const backendSteps = PUBLISH_STEPS.flatMap((step, index): PublishTimelineStep[] => {
    if (plannedStepKeys && !plannedStepKeys.has(step.key)) return [];
    // Without a plan, a successful result must not report groups that were never observed.
    if (
      !plannedStepKeys &&
      options.isPublished &&
      !events[step.key] &&
      !ALWAYS_VISIBLE_STEP_KEYS.has(step.key)
    ) {
      return [];
    }

    const event = events[step.key];
    const state: PublishStepState =
      event?.state ?? (index < lastReportedIndex ? "passed" : "pending");
    return [
      {
        key: step.key,
        label: step.label,
        state,
        message: event?.message,
      },
    ];
  });

  if (!options.isPublished) {
    return [...LOCAL_STEPS, ...backendSteps];
  }

  // The channel may drop while the request still succeeds; a published response is authoritative.
  return [
    ...LOCAL_STEPS,
    ...backendSteps.map((step) => {
      const state: PublishStepState = step.state === "failed" ? "failed" : "passed";
      return { ...step, state };
    }),
  ];
};
