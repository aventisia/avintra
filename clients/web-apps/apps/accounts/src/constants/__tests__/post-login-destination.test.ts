import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { rememberDesktopIntent } from "../desktop-intent.util";
import {
  buildOnboardingUrl,
  getOnboardingIntent,
  rememberSsoOnboardingIntent,
  takeSsoOnboardingIntent,
} from "../post-login-destination.constant";

const location = { search: "" };
const stored = new Map<string, string>();

const STATE = "s".repeat(20);
const CHALLENGE = "c".repeat(43);
const desktopParams = `intent=desktop&state=${STATE}&challenge=${CHALLENGE}&port=48921&computer=Laptop`;

const intentQuery = () => `?${desktopParams}`;
const onboarding = "/accounts/onboarding";

beforeEach(() => {
  location.search = "";
  stored.clear();
  vi.stubEnv("VITE_ACCOUNTS_PATH", "/accounts/");
  vi.stubGlobal("window", { location });
  vi.stubGlobal("sessionStorage", {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => void stored.set(key, value),
    removeItem: (key: string) => void stored.delete(key),
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("single sign-on onboarding intent", () => {
  const loginUrl =
    "https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize?state=entra-state";
  const intent = { hasPlanIntent: true, currency: "EUR", frequency: "yearly" };

  it("remembers the choices for the matching Entra state only", () => {
    rememberSsoOnboardingIntent(loginUrl, intent);

    expect(takeSsoOnboardingIntent("another-state")).toBeNull();
    expect(takeSsoOnboardingIntent("entra-state")).toEqual(intent);
    expect(takeSsoOnboardingIntent("entra-state")).toBeNull();
  });

  it("ignores a remembered intent after ten minutes", () => {
    const now = vi.spyOn(Date, "now").mockReturnValue(1_000);
    rememberSsoOnboardingIntent(loginUrl, intent);
    now.mockReturnValue(1_000 + 10 * 60 * 1000 + 1);

    expect(takeSsoOnboardingIntent("entra-state")).toBeNull();
    now.mockRestore();
  });

  it("keeps the paid-plan flag when the server omits currency and frequency", () => {
    rememberSsoOnboardingIntent(loginUrl, {
      hasPlanIntent: true,
    } as unknown as Parameters<typeof rememberSsoOnboardingIntent>[1]);

    expect(takeSsoOnboardingIntent("entra-state")).toEqual({
      hasPlanIntent: true,
      currency: null,
      frequency: null,
    });
  });
});

describe("getOnboardingIntent", () => {
  it("reads the paid-plan flag and chosen billing options from the address", () => {
    location.search = "?plan=Team&currency=EUR&frequency=yearly";

    expect(getOnboardingIntent()).toEqual({
      hasPlanIntent: true,
      currency: "EUR",
      frequency: "yearly",
    });
  });

  it("treats Starter and a missing query as no paid-plan intent", () => {
    location.search = "?plan=Starter&currency=INR";

    expect(getOnboardingIntent()).toEqual({
      hasPlanIntent: false,
      currency: "INR",
      frequency: null,
    });
  });
});

describe("buildOnboardingUrl", () => {
  it("keeps a chosen plan from the current query", () => {
    location.search = "?plan=Team&currency=USD&frequency=yearly";

    expect(buildOnboardingUrl()).toBe(`${onboarding}?plan=Team&currency=USD&frequency=yearly`);
  });

  it("adds the fallback plan when the provider round trip lost the query", () => {
    expect(buildOnboardingUrl({ hasPlanIntent: true, currency: null, frequency: null })).toBe(
      `${onboarding}?plan=Pro`,
    );
  });

  it("keeps the server-confirmed currency and frequency after the provider round trip", () => {
    expect(buildOnboardingUrl({ hasPlanIntent: true, currency: "EUR", frequency: "yearly" })).toBe(
      `${onboarding}?plan=Pro&currency=EUR&frequency=yearly`,
    );
  });

  it("keeps server-confirmed billing choices without adding a bare plan", () => {
    expect(buildOnboardingUrl({ hasPlanIntent: false, currency: "EUR", frequency: "yearly" })).toBe(
      `${onboarding}?currency=EUR&frequency=yearly`,
    );
  });

  it("does not overwrite a plan that is still known", () => {
    location.search = "?plan=Team";

    expect(buildOnboardingUrl({ hasPlanIntent: true, currency: null, frequency: null })).toBe(
      `${onboarding}?plan=Team`,
    );
  });

  it("keeps the fallback plan alongside a desktop hand-back", () => {
    location.search = intentQuery();
    rememberDesktopIntent();
    location.search = "";

    expect(buildOnboardingUrl({ hasPlanIntent: true, currency: null, frequency: null })).toBe(
      `${onboarding}?plan=Pro&${desktopParams}`,
    );
  });
});
