import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getSocialSignInDestination } from "../sign-in-destination.util";

vi.mock("@avplatform/layout/default-pages", () => ({
  getSameOriginRedirectPath: (redirect: string | null) => redirect,
}));

const location = { search: "", origin: "https://app.example" };
const stored = new Map<string, string>();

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

describe("getSocialSignInDestination", () => {
  it("keeps the server-confirmed plan, currency and frequency on onboarding", () => {
    expect(
      getSocialSignInDestination(
        { redirectUrl: "/workspace/", hasPlanIntent: true, currency: "EUR", frequency: "yearly" },
        "person@example.com",
      ),
    ).toBe("/accounts/onboarding?plan=Pro&currency=EUR&frequency=yearly");
  });

  it("does not send a sign-in without a plan to onboarding", () => {
    expect(
      getSocialSignInDestination(
        { redirectUrl: "/workspace/", hasPlanIntent: false, currency: "EUR", frequency: "yearly" },
        "person@example.com",
      ),
    ).toBe("/workspace/");
  });
});
