import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getSessionEndedUrl } from "../redirect-util";

beforeEach(() => {
  vi.stubEnv("VITE_ACCOUNTS_PATH", "/accounts/");
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("getSessionEndedUrl", () => {
  it("returns the accounts desktop sign-in screen", () => {
    expect(getSessionEndedUrl()).toBe("/accounts/desktop/sign-in");
  });

  it("keeps the accounts path of a deployment", () => {
    vi.stubEnv("VITE_ACCOUNTS_PATH", "/portal/auth/");

    expect(getSessionEndedUrl()).toBe("/portal/auth/desktop/sign-in");
  });
});
