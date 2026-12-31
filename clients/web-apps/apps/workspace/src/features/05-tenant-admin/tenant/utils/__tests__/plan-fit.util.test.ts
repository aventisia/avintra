import { describe, expect, it } from "vitest";

import { PlanDto, PlanFeatureDto, PlanUsageDto } from "../../dtos/current-plan-dto.ee";
import { SubscriptionPlanDTO } from "../../dtos/subscription-plans-dto.ee";
import { getPlanFitProblems, getPlanFitState, isPlanLimitReduced } from "../plan-fit.util.ee";

const feature = (overrides: Partial<PlanFeatureDto> = {}): PlanFeatureDto => ({
  maxCredits: 500,
  maxPublishedItems: 0,
  historyRetentionDays: 30,
  maxSpaces: 0,
  storageLimitMB: 200,
  maxUsers: 0,
  ...overrides,
});

const plan = (overrides: Partial<SubscriptionPlanDTO> = {}): SubscriptionPlanDTO => ({
  id: "starter",
  uniqueName: "starter-monthly-inr",
  name: "Starter",
  type: "Starter",
  frequency: "Monthly",
  currency: "INR",
  maxCredits: 500,
  maxPublishedItems: 0,
  historyRetentionDays: 1,
  price: 0,
  maxSpaces: 1,
  storageLimitMB: 50,
  maxUsers: 3,
  ...overrides,
});

const usage = (overrides: Partial<Record<string, number>> = {}): PlanUsageDto[] => [
  { resourceName: "PublishedItems", used: overrides.published ?? 0, limit: 0, unit: "number" },
  { resourceName: "Spaces", used: overrides.spaces ?? 0, limit: 0, unit: "number" },
  { resourceName: "Storage", used: overrides.storage ?? 0, limit: 200, unit: "MB" },
];

const currentPlan = (overrides: Partial<PlanDto> = {}): PlanDto => ({
  planName: "Pro",
  planType: "Pro",
  frequency: "Yearly",
  price: 100,
  currency: "INR",
  availableCredits: 500,
  feature: feature(),
  usage: usage({ spaces: 2, storage: 120 }),
  ...overrides,
});

describe("isPlanLimitReduced", () => {
  it("treats a finite limit replacing an unlimited one as a reduction", () => {
    expect(isPlanLimitReduced(0, 50)).toBe(true);
  });

  it("does not treat an unlimited target or an equal or larger limit as a reduction", () => {
    expect(isPlanLimitReduced(50, 0)).toBe(false);
    expect(isPlanLimitReduced(50, 50)).toBe(false);
    expect(isPlanLimitReduced(50, 200)).toBe(false);
  });
});

describe("getPlanFitProblems", () => {
  it("reports spaces and storage over a smaller plan's limits", () => {
    const problems = getPlanFitProblems(
      usage({ published: 100, spaces: 2, storage: 120 }),
      feature(),
      plan({ maxPublishedItems: 1 }),
    );

    expect(problems.map((problem) => problem.resource)).toEqual(["Spaces", "Storage"]);
    expect(problems[0].message).toContain("2 used, limit 1");
    expect(problems[1].message).toContain("120 MB used, limit 50 MB");
  });

  it("reports nothing when usage fits the smaller plan", () => {
    expect(getPlanFitProblems(usage({ spaces: 1, storage: 50 }), feature(), plan())).toEqual([]);
  });

  it("does not run for a plan change that reduces no limit", () => {
    expect(
      getPlanFitProblems(
        usage({ spaces: 3, storage: 120 }),
        feature({ maxSpaces: 5 }),
        plan({ maxSpaces: 0, storageLimitMB: 0 }),
      ),
    ).toEqual([]);
  });

  it("ignores limits of zero or less", () => {
    expect(
      getPlanFitProblems(
        usage({ spaces: 100, storage: 500 }),
        feature({ storageLimitMB: 0 }),
        plan({ maxSpaces: 100, storageLimitMB: 0 }),
      ),
    ).toEqual([]);
  });

  it("ignores published-agent limits", () => {
    expect(
      getPlanFitProblems(
        usage({ published: 100, spaces: 1, storage: 50 }),
        feature({ maxPublishedItems: 0 }),
        plan({ maxPublishedItems: 1 }),
      ),
    ).toEqual([]);
  });
});

describe("getPlanFitState", () => {
  it("reports fit problems once the current plan has loaded", () => {
    const state = getPlanFitState({
      isFrequencyChange: false,
      selectedPlan: plan(),
      currentPlan: currentPlan(),
      isCurrentPlanPending: false,
      isCurrentPlanError: false,
    });

    expect(state.fitCheckUnavailable).toBe(false);
    expect(state.fitCheckPending).toBe(false);
    expect(state.fitProblems.map((problem) => problem.resource)).toEqual(["Spaces", "Storage"]);
  });

  it("stays pending while current usage loads for a selected plan", () => {
    const state = getPlanFitState({
      isFrequencyChange: false,
      selectedPlan: plan(),
      currentPlan: undefined,
      isCurrentPlanPending: true,
      isCurrentPlanError: false,
    });

    expect(state).toEqual({
      fitCheckUnavailable: false,
      fitCheckPending: true,
      fitProblems: [],
    });
  });

  it("marks the fit check unavailable on error or a settled lookup with no current plan", () => {
    const onError = getPlanFitState({
      isFrequencyChange: false,
      selectedPlan: plan(),
      currentPlan: currentPlan(),
      isCurrentPlanPending: false,
      isCurrentPlanError: true,
    });
    const noCurrentPlan = getPlanFitState({
      isFrequencyChange: false,
      selectedPlan: plan(),
      currentPlan: undefined,
      isCurrentPlanPending: false,
      isCurrentPlanError: false,
    });

    expect(onError.fitCheckUnavailable).toBe(true);
    expect(onError.fitCheckPending).toBe(false);
    expect(onError.fitProblems).toEqual([]);
    expect(noCurrentPlan.fitCheckUnavailable).toBe(true);
    expect(noCurrentPlan.fitCheckPending).toBe(false);
    expect(noCurrentPlan.fitProblems).toEqual([]);
  });

  it("skips the fit check for frequency changes and when no plan is selected", () => {
    const frequencyChange = getPlanFitState({
      isFrequencyChange: true,
      selectedPlan: plan(),
      currentPlan: undefined,
      isCurrentPlanPending: true,
      isCurrentPlanError: true,
    });
    const noSelection = getPlanFitState({
      isFrequencyChange: false,
      selectedPlan: undefined,
      currentPlan: undefined,
      isCurrentPlanPending: true,
      isCurrentPlanError: true,
    });

    expect(frequencyChange).toEqual({
      fitCheckUnavailable: false,
      fitCheckPending: false,
      fitProblems: [],
    });
    expect(noSelection).toEqual({
      fitCheckUnavailable: false,
      fitCheckPending: false,
      fitProblems: [],
    });
  });
});
