import { useUserSessionStore } from "@avplatform/ui/stores";

const NO_ROLES: string[] = [];

/**
 * Role flags the Agents page branches on: developers get the Build section, TU holders get the
 * Assigned section, and a TU-only caller gets only that section.
 */
export const useAgentRoles = () => {
  const userRoles = useUserSessionStore((state) => state.userSession?.userRoles ?? NO_ROLES);
  const hasTD = userRoles.includes("TD");
  const hasTU = userRoles.includes("TU");

  return { hasTD, hasTU, isTuOnly: hasTU && !hasTD };
};
