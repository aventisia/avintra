import { getSameOriginRedirectPath } from "@avplatform/layout/default-pages";

import {
  getDesktopConfirmationAppPath,
  getDesktopConfirmationPath,
} from "@/constants/desktop-intent.util";
import {
  type OnboardingIntent,
  buildOnboardingUrl,
  getPostLoginDestination,
  resolvePostLoginDestination,
} from "@/constants/post-login-destination.constant";

type SocialSignInIntent = OnboardingIntent & { redirectUrl: string | null };

/** The `/redirect` screen path that shows `msg` while it sends the browser on to `destination`. */
const buildRedirectPath = (destination: string, msg = "Logging in...") =>
  `/redirect?msg=${encodeURIComponent(msg)}&url=${encodeURIComponent(destination)}`;

/** The next screen after a sign-in: the desktop confirmation during a hand-back, else the redirect screen. */
const getPostLoginPath = (email: string): string =>
  getDesktopConfirmationPath() ?? buildRedirectPath(resolvePostLoginDestination(email));

/**
 * Where a Google or GitHub sign-in lands: onboarding when a paid plan was chosen, otherwise the
 * same-origin page it started from, the desktop confirmation during a hand-back, or the default app.
 */
const getSocialSignInDestination = (
  { redirectUrl, ...intent }: SocialSignInIntent,
  email: string,
): string => {
  if (intent.hasPlanIntent) return buildOnboardingUrl(intent);

  return (
    getSameOriginRedirectPath(redirectUrl, window.location.origin) ??
    getDesktopConfirmationAppPath() ??
    getPostLoginDestination(email)
  );
};

export { buildRedirectPath, getPostLoginPath, getSocialSignInDestination };
