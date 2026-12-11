import { describe, expect, it } from "vitest";

import type { PublishProgressDto } from "../../dtos/publish-progress.dto";
import { getPublishStepKey } from "../publish-step-key.util";
import { buildPublishTimeline } from "../publish-steps.util";

const event = (
  phase: string,
  group: string | undefined,
  state: PublishProgressDto["state"],
  message?: string,
): PublishProgressDto => ({
  flowVersionId: "version-1",
  phase,
  group,
  state,
  message,
  timestamp: "2026-12-11T10:00:00.000Z",
});

const planEvent = (groups: string[]): PublishProgressDto => ({
  ...event("plan", undefined, "passed"),
  groups,
});

describe("buildPublishTimeline", () => {
  it("renders save and graph validation as done and every backend phase as pending", () => {
    const timeline = buildPublishTimeline({}, { isPublished: false });

    expect(timeline.slice(0, 2).map((step) => step.state)).toEqual(["passed", "passed"]);
    expect(timeline.slice(2).every((step) => step.state === "pending")).toBe(true);
    expect(timeline.some((step) => step.label === "Clone Production resources: tools")).toBe(true);
  });

  it("marks the running and failed phases with the failure message", () => {
    const timeline = buildPublishTimeline(
      {
        [getPublishStepKey("collect")]: event("collect", undefined, "passed"),
        [getPublishStepKey("clone", "Tools")]: event(
          "clone",
          "Tools",
          "failed",
          "Cannot publish: the following tool(s) were not found: tool 'x'.",
        ),
      },
      { isPublished: false },
    );

    expect(timeline.find((step) => step.key === getPublishStepKey("collect"))?.state).toBe(
      "passed",
    );

    const failedStep = timeline.find((step) => step.key === getPublishStepKey("clone", "Tools"));

    expect(failedStep?.state).toBe("failed");
    expect(failedStep?.message).toContain("tool 'x'");
  });

  it("treats a published response as authoritative when live events were missed", () => {
    const timeline = buildPublishTimeline(
      { [getPublishStepKey("collect")]: event("collect", undefined, "passed") },
      { isPublished: true },
    );

    expect(timeline.every((step) => step.state === "passed")).toBe(true);
  });

  it("fills earlier steps as passed when only a later event arrived", () => {
    const timeline = buildPublishTimeline(
      { [getPublishStepKey("clone", "Tools")]: event("clone", "Tools", "running") },
      { isPublished: false },
    );
    const cloneIndex = timeline.findIndex(
      (step) => step.key === getPublishStepKey("clone", "Tools"),
    );

    expect(cloneIndex).toBeGreaterThan(0);
    expect(timeline.slice(0, cloneIndex).every((step) => step.state === "passed")).toBe(true);
    expect(timeline[cloneIndex].state).toBe("running");
  });

  it("lists only the resource groups reported in the plan", () => {
    const timeline = buildPublishTimeline(
      { [getPublishStepKey("plan")]: planEvent(["Tools"]) },
      { isPublished: false },
    );
    const keys = timeline.map((step) => step.key);

    expect(keys).toContain(getPublishStepKey("collect"));
    expect(keys).toContain(getPublishStepKey("dev-access", "Tools"));
    expect(keys).toContain(getPublishStepKey("clone", "Tools"));
    expect(keys).toContain(getPublishStepKey("prod-access", "Tools"));
    expect(keys).toContain(getPublishStepKey("finalize"));
    expect(keys).not.toContain(getPublishStepKey("dev-access", "Queues"));
    expect(keys).not.toContain(getPublishStepKey("clone", "Knowledge bases"));
    expect(keys).not.toContain(getPublishStepKey("prod-access", "Credentials"));
  });

  it("keeps only collect and finalize when the plan reports no groups", () => {
    const timeline = buildPublishTimeline(
      { [getPublishStepKey("plan")]: planEvent([]) },
      { isPublished: false },
    );
    const backendKeys = timeline.slice(2).map((step) => step.key);

    expect(backendKeys).toEqual([getPublishStepKey("collect"), getPublishStepKey("finalize")]);
  });

  it("keeps every group visible when the plan was missed", () => {
    const timeline = buildPublishTimeline({}, { isPublished: false });

    expect(timeline.some((step) => step.key === getPublishStepKey("clone", "Queues"))).toBe(true);
  });

  it("resolves the group list from a phase event when the plan event was lost", () => {
    const timeline = buildPublishTimeline(
      {
        [getPublishStepKey("clone", "Tools")]: {
          ...event("clone", "Tools", "passed"),
          groups: ["Tools"],
        },
      },
      { isPublished: false },
    );
    const keys = timeline.map((step) => step.key);

    expect(keys).not.toContain(getPublishStepKey("clone", "Queues"));
    expect(keys).toContain(getPublishStepKey("clone", "Tools"));
  });

  it("does not mark unobserved groups passed on success without a plan", () => {
    const timeline = buildPublishTimeline(
      { [getPublishStepKey("collect")]: event("collect", undefined, "passed") },
      { isPublished: true },
    );
    const keys = timeline.map((step) => step.key);

    expect(keys).toContain(getPublishStepKey("collect"));
    expect(keys).toContain(getPublishStepKey("finalize"));
    expect(keys).not.toContain(getPublishStepKey("clone", "Queues"));
    expect(keys).not.toContain(getPublishStepKey("dev-access", "Credentials"));
  });
});
