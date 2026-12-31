import type { PlanDto, PlanFeatureDto, PlanUsageDto } from "../dtos/current-plan-dto.ee";
import type { SubscriptionPlanDTO } from "../dtos/subscription-plans-dto.ee";
import { formatCount, formatStorage, isUnlimited } from "./plan-display.util.ee";

/** One resource whose tenant usage exceeds a smaller plan's limit. */
export type PlanFitProblem = {
  resource: "Spaces" | "Storage";
  message: string;
};

/** Fit-check state for the plan picker's selected plan. */
export type PlanFitState = {
  fitCheckUnavailable: boolean;
  fitCheckPending: boolean;
  fitProblems: PlanFitProblem[];
};

const usageUsed = (usage: PlanUsageDto[] | undefined, resourceName: string) =>
  usage?.find((item) => item.resourceName === resourceName)?.used ?? 0;

/**
 * True when the target limit is finite and below the current limit (or replaces an unlimited one).
 */
export const isPlanLimitReduced = (currentLimit: number, targetLimit: number) =>
  !isUnlimited(targetLimit) && (isUnlimited(currentLimit) || targetLimit < currentLimit);

/**
 * Lists the tenant's usage that exceeds a smaller plan's limits.
 */
export const getPlanFitProblems = (
  usage: PlanUsageDto[] | undefined,
  currentFeature: PlanFeatureDto | undefined,
  plan: SubscriptionPlanDTO | undefined,
): PlanFitProblem[] => {
  if (!usage || !currentFeature || !plan) return [];

  const isSmallerPlan =
    isPlanLimitReduced(currentFeature.maxSpaces, plan.maxSpaces) ||
    isPlanLimitReduced(currentFeature.storageLimitMB, plan.storageLimitMB);
  if (!isSmallerPlan) return [];

  const problems: PlanFitProblem[] = [];

  const spacesUsed = usageUsed(usage, "Spaces");
  if (!isUnlimited(plan.maxSpaces) && spacesUsed > plan.maxSpaces) {
    problems.push({
      resource: "Spaces",
      message: `Spaces: ${formatCount(spacesUsed)} used, limit ${formatCount(plan.maxSpaces)} - delete ${formatCount(spacesUsed - plan.maxSpaces)}.`,
    });
  }

  const storageUsed = usageUsed(usage, "Storage");
  if (!isUnlimited(plan.storageLimitMB) && storageUsed > plan.storageLimitMB) {
    problems.push({
      resource: "Storage",
      message: `Storage: ${formatStorage(storageUsed)} used, limit ${formatStorage(plan.storageLimitMB)} - free ${formatStorage(storageUsed - plan.storageLimitMB)}.`,
    });
  }

  return problems;
};

/**
 * Derives the picker's pending, unavailable and exceeded-limit state for the selected plan.
 */
export const getPlanFitState = ({
  isFrequencyChange,
  selectedPlan,
  currentPlan,
  isCurrentPlanPending,
  isCurrentPlanError,
}: {
  isFrequencyChange: boolean;
  selectedPlan: SubscriptionPlanDTO | undefined;
  currentPlan: PlanDto | undefined;
  isCurrentPlanPending: boolean;
  isCurrentPlanError: boolean;
}): PlanFitState => {
  const fitCheckUnavailable =
    !isFrequencyChange &&
    !!selectedPlan &&
    (isCurrentPlanError || (!isCurrentPlanPending && !currentPlan));
  const fitCheckPending =
    !isFrequencyChange && !!selectedPlan && !fitCheckUnavailable && isCurrentPlanPending;
  const fitProblems =
    isFrequencyChange || !selectedPlan || fitCheckUnavailable || fitCheckPending
      ? []
      : getPlanFitProblems(currentPlan?.usage, currentPlan?.feature, selectedPlan);

  return { fitCheckUnavailable, fitCheckPending, fitProblems };
};
