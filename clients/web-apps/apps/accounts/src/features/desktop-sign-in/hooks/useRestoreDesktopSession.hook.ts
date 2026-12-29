import { refreshSession } from "@avplatform/ui/apis/accounts-me-apis";
import { setUserSessionLocally } from "@avplatform/ui/utils";
import { useEffect, useState } from "react";

import { resolvePostLoginDestination } from "@/constants/post-login-destination.constant";
import { ADD_TENANT, NO_ACTIVE_SUBSCRIPTION } from "@/constants/variables";

type RestoreState = "restoring" | "signed-out";

// IMPORTANT NOTE: the silent check runs once per page load even when StrictMode replays the mount.
let hasStarted = false;

const isOnboardingUnfinished = (message: string) =>
  message.includes(ADD_TENANT) || message.includes(NO_ACTIVE_SUBSCRIPTION);

/** Looks for a live session on the service origin, so a reopened app skips the browser sign-in. */
const useRestoreDesktopSession = () => {
  const [state, setState] = useState<RestoreState>("restoring");

  useEffect(() => {
    if (hasStarted) return;
    hasStarted = true;

    void refreshSession({ silent: true }).then((response) => {
      if (!response || isOnboardingUnfinished(response.message)) {
        setState("signed-out");
        return;
      }

      const session = setUserSessionLocally(response.data);

      // IMPORTANT NOTE: a restore is not a fresh sign-in, so the workspace must not show its welcome.
      window.location.assign(resolvePostLoginDestination(session.email));
    });
  }, []);

  return state;
};

export { useRestoreDesktopSession };
