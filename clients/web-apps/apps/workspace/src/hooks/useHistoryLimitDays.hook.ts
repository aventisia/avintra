import { useUserSessionStore } from "@avplatform/ui/stores";

/**
 * Returns the days of history the signed-in plan may view, or undefined when unlimited.
 */
export const useHistoryLimitDays = () => {
  const isCommunityDeployment = useUserSessionStore(
    (state) => state.userSession?.deploymentType === "Community",
  );
  const isStarterPlan = useUserSessionStore((state) => state.userSession?.planType === "Starter");

  return isCommunityDeployment || isStarterPlan ? 1 : undefined;
};
