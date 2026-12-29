import { getSameOriginRedirectPath } from "@avplatform/layout/default-pages";
import { toast } from "@avplatform/ui/sonner";
import { markFreshLogin, setUserSessionLocally } from "@avplatform/ui/utils";
import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { getDesktopConfirmationAppPath } from "@/constants/desktop-intent.util";
import {
  buildOnboardingUrl,
  getPostLoginDestination,
  takeSsoOnboardingIntent,
} from "@/constants/post-login-destination.constant";
import { ADD_TENANT, NO_ACTIVE_SUBSCRIPTION } from "@/constants/variables";

import { validateEntraToken } from "./sso-redirect-apis";

export const useValidateEntraTokenMutation = () => {
  const navigate = useNavigate();

  const { mutate: validateEntraTokenMutation } = useMutation({
    mutationFn: ({ code, state }: { code: string; state: string | null }) =>
      validateEntraToken(code, state),
    onSuccess: ({ data, message }, { state }) => {
      const onboardingIntent = takeSsoOnboardingIntent(state);
      if (
        message.includes(ADD_TENANT) ||
        message.includes(NO_ACTIVE_SUBSCRIPTION) ||
        onboardingIntent?.hasPlanIntent
      ) {
        window.location.href = buildOnboardingUrl(onboardingIntent ?? undefined);
      } else {
        markFreshLogin();
        const userSession = setUserSessionLocally(data);

        const redirect = getSameOriginRedirectPath(
          new URLSearchParams(window.location.search).get("redirect"),
          window.location.origin,
        );
        window.location.assign(
          redirect ?? getDesktopConfirmationAppPath() ?? getPostLoginDestination(userSession.email),
        );
      }
    },
    onError: () => {
      toast.error("We could not sign you in. Please try again.");
      navigate("/login");
    },
  });

  return { validateEntraTokenMutation };
};
