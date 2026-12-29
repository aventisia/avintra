import { withDesktopIntent } from "./desktop-intent.util";

/**
 * The email domain that identifies Aventisia employees. Users logging in with
 * this domain are routed to the Atlas app; everyone else goes to the workspace app.
 */
const AVENTISIA_EMAIL_DOMAIN = "@aventisia.com";

/**
 * Indicates whether the app is running inside the Tauri desktop shell.
 *
 * Tauri v2 injects the `__TAURI_INTERNALS__` global into the webview, so this is
 * the reliable signal (the older `"isTauri" in window` check is not set by Tauri v2).
 */
const isTauri = (): boolean => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

/**
 * Determines the post-login destination app path.
 *
 * - When running inside the Tauri desktop app → Workspace app (straight to workspace)
 * - Otherwise (browser):
 *   - Emails ending in `@aventisia.com` (Aventisia employees) → Atlas app
 *   - All other users → Workspace app
 *
 * @param email The user's email address (from the decoded JWT `uname`).
 * @returns The base path of the destination app (e.g. `/atlas/` or `/workspace/`).
 */
const getPostLoginDestination = (email: string): string => {
  if (isTauri()) {
    return import.meta.env.VITE_WORKSPACE_PATH;
  }

  const normalizedEmail = email?.toLowerCase() ?? "";
  return normalizedEmail.endsWith(AVENTISIA_EMAIL_DOMAIN)
    ? import.meta.env.VITE_ATLAS_PATH
    : import.meta.env.VITE_WORKSPACE_PATH;
};

const getSameOriginRedirect = (): string | null => {
  try {
    const redirect = new URLSearchParams(window.location.search).get("redirect");
    if (!redirect) return null;

    const url = new URL(decodeURIComponent(redirect), window.location.origin);
    return url.origin === window.location.origin ? url.href : null;
  } catch {
    return null;
  }
};

/**
 * Resolves where to send a signed-in user: the same-origin `redirect` query param when present,
 * otherwise the default app for their email.
 */
const resolvePostLoginDestination = (email: string): string =>
  getSameOriginRedirect() ?? getPostLoginDestination(email);

/** True when the user arrived intending to buy a paid plan (a `plan` query param other than Starter). */
const hasPlanIntent = (): boolean => {
  const plan = new URLSearchParams(window.location.search).get("plan");
  return plan !== null && plan.toLowerCase() !== "starter";
};

type OnboardingIntent = {
  hasPlanIntent: boolean;
  currency: string | null;
  frequency: string | null;
};

type StoredSsoOnboardingIntent = OnboardingIntent & {
  state: string;
  savedAt: number;
};

const SSO_ONBOARDING_INTENT_STORAGE_KEY = "ssoOnboardingIntent";
// IMPORTANT NOTE: the Entra state lives 10 minutes on the server, so a remembered intent must expire with it.
const SSO_ONBOARDING_INTENT_TTL_MS = 10 * 60 * 1000;

/** The onboarding choices in the current address, before a provider round trip loses them. */
const getOnboardingIntent = (): OnboardingIntent => {
  const query = new URLSearchParams(window.location.search);

  return {
    hasPlanIntent: hasPlanIntent(),
    currency: query.get("currency"),
    frequency: query.get("frequency"),
  };
};

const clearStoredSsoOnboardingIntent = (): void => {
  try {
    sessionStorage.removeItem(SSO_ONBOARDING_INTENT_STORAGE_KEY);
  } catch {
    return;
  }
};

const readStoredSsoOnboardingIntent = (): StoredSsoOnboardingIntent | null => {
  try {
    const stored = sessionStorage.getItem(SSO_ONBOARDING_INTENT_STORAGE_KEY);
    if (!stored) return null;

    const saved = JSON.parse(stored) as Partial<StoredSsoOnboardingIntent> | null;
    if (
      !saved ||
      typeof saved !== "object" ||
      typeof saved.state !== "string" ||
      typeof saved.savedAt !== "number" ||
      typeof saved.hasPlanIntent !== "boolean" ||
      (saved.currency !== null && typeof saved.currency !== "string") ||
      (saved.frequency !== null && typeof saved.frequency !== "string")
    ) {
      clearStoredSsoOnboardingIntent();
      return null;
    }

    if (Date.now() - saved.savedAt > SSO_ONBOARDING_INTENT_TTL_MS) {
      clearStoredSsoOnboardingIntent();
      return null;
    }

    return saved as StoredSsoOnboardingIntent;
  } catch {
    return null;
  }
};

/** Remembers the onboarding choices of a social attempt that continues through single sign-on. */
const rememberSsoOnboardingIntent = (loginUrl: string, intent: OnboardingIntent): void => {
  try {
    const state = new URL(loginUrl).searchParams.get("state");
    if (!state) return;

    sessionStorage.setItem(
      SSO_ONBOARDING_INTENT_STORAGE_KEY,
      JSON.stringify({
        hasPlanIntent: intent.hasPlanIntent,
        currency: intent.currency ?? null,
        frequency: intent.frequency ?? null,
        state,
        savedAt: Date.now(),
      }),
    );
  } catch {
    return;
  }
};

/** Returns and clears the onboarding choices remembered for this single sign-on state. */
const takeSsoOnboardingIntent = (state: string | null): OnboardingIntent | null => {
  if (!state) return null;

  const saved = readStoredSsoOnboardingIntent();
  if (!saved || saved.state !== state) return null;

  clearStoredSsoOnboardingIntent();

  return {
    hasPlanIntent: saved.hasPlanIntent,
    currency: saved.currency,
    frequency: saved.frequency,
  };
};

/**
 * Builds the onboarding URL, keeping the chosen plan, currency and frequency from the
 * current query string. Social sign-in loses the query on the provider round trip, so
 * callers with a server-confirmed intent pass it to keep its currency and frequency and
 * land on a generic Pro checkout when a paid plan was chosen. A desktop hand-back keeps
 * its attempt through onboarding so the confirmation is reached after the plan step.
 */
const buildOnboardingUrl = (intent?: OnboardingIntent): string => {
  const current = new URLSearchParams(window.location.search);
  const kept = new URLSearchParams();
  const plan = current.get("plan") ?? (intent?.hasPlanIntent ? "Pro" : null);
  const currency = intent?.currency ?? current.get("currency");
  const frequency = intent?.frequency ?? current.get("frequency");
  if (plan) kept.set("plan", plan);
  if (currency) kept.set("currency", currency);
  if (frequency) kept.set("frequency", frequency);
  withDesktopIntent(kept);
  const base = `${import.meta.env.VITE_ACCOUNTS_PATH}onboarding`;
  const search = kept.toString();
  return search ? `${base}?${search}` : base;
};

export {
  AVENTISIA_EMAIL_DOMAIN,
  buildOnboardingUrl,
  getOnboardingIntent,
  getPostLoginDestination,
  hasPlanIntent,
  type OnboardingIntent,
  rememberSsoOnboardingIntent,
  resolvePostLoginDestination,
  takeSsoOnboardingIntent,
};
