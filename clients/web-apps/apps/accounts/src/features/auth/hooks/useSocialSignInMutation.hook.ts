import { getSameOriginRedirectPath } from "@avplatform/layout/default-pages";
import { getSocialLoginUrl } from "@avplatform/ui/apis/accounts-auth-apis";
import { toast } from "@avplatform/ui/sonner";
import { useMutation } from "@tanstack/react-query";

import { getDesktopConfirmationAppPath } from "@/constants/desktop-intent.util";
import { getOnboardingIntent } from "@/constants/post-login-destination.constant";

/** Starts a Google or GitHub sign-in by sending the browser to the provider. */
const useSocialSignInMutation = () => {
  const {
    mutate: socialSignInMutation,
    isPending,
    variables,
  } = useMutation({
    mutationFn: (provider: string) => {
      const redirect = new URLSearchParams(window.location.search).get("redirect");
      const { hasPlanIntent: planIntent, currency, frequency } = getOnboardingIntent();

      return getSocialLoginUrl(
        provider,
        getDesktopConfirmationAppPath() ??
          getSameOriginRedirectPath(redirect, window.location.origin),
        planIntent,
        currency,
        frequency,
      );
    },
    onSuccess: ({ data }) => {
      if (!data) {
        toast.error("Something went wrong. Please try again.");
        return;
      }

      window.location.assign(data);
    },
    onError: (error) => {
      toast.error(String(error));
    },
  });

  return { socialSignInMutation, pendingProvider: isPending ? variables : undefined };
};

export { useSocialSignInMutation };
