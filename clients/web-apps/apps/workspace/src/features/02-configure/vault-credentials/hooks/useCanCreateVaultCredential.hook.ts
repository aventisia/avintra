import { useUserSessionStore } from "@avplatform/ui/stores";

import { ROLE_OM, ROLE_TA, ROLE_TD } from "@/constants/roles";
import { useEnvironmentStore } from "@/stores/environment-store";

const CREDENTIAL_WRITER_ROLES = [ROLE_TA, ROLE_OM, ROLE_TD];
const NO_ROLES: string[] = [];

/** True when the current environment and role allow creating vault credentials from a picker. */
export const useCanCreateVaultCredential = () => {
  const userRoles = useUserSessionStore((state) => state.userSession?.userRoles) ?? NO_ROLES;
  const isProd = useEnvironmentStore((state) => state.env === "prod");
  // IMPORTANT NOTE: PROD blocks Configure creates, so the row would only open a blocked dialog.
  return !isProd && userRoles.some((role) => CREDENTIAL_WRITER_ROLES.includes(role));
};
