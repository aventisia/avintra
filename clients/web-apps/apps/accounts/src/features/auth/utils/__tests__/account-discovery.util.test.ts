import { describe, expect, it, vi } from "vitest";

import { resolveExistingAccountDiscovery } from "../account-discovery.util";

const lookup = {
  userName: "person@example.com",
  ssoConfigJson: null,
  socialLoginProvider: null,
  hasPassword: false,
};

describe("resolveExistingAccountDiscovery", () => {
  it("stops a passwordless provider account at social-only without starting the provider redirect", async () => {
    const getProviderLoginUrl = vi.fn(async () => "https://accounts.google.com/auth");

    await expect(
      resolveExistingAccountDiscovery(
        { ...lookup, socialLoginProvider: "Google" },
        getProviderLoginUrl,
      ),
    ).resolves.toEqual({
      kind: "social-only",
      email: "person@example.com",
      provider: "Google",
    });
    expect(getProviderLoginUrl).not.toHaveBeenCalled();
  });

  it("keeps the provider redirect for an account that also has a password", async () => {
    const getProviderLoginUrl = vi.fn(async () => "https://accounts.google.com/auth");

    await expect(
      resolveExistingAccountDiscovery(
        { ...lookup, socialLoginProvider: "GitHub", hasPassword: true },
        getProviderLoginUrl,
      ),
    ).resolves.toEqual({
      kind: "redirect",
      email: "person@example.com",
      url: "https://accounts.google.com/auth",
    });
    expect(getProviderLoginUrl).toHaveBeenCalledWith("GitHub");
  });

  it("falls back to the password step when a password-holding provider redirect cannot start", async () => {
    const getProviderLoginUrl = vi.fn(async () => null);

    await expect(
      resolveExistingAccountDiscovery(
        { ...lookup, socialLoginProvider: "Google", hasPassword: true },
        getProviderLoginUrl,
      ),
    ).resolves.toEqual({ kind: "password", email: "person@example.com" });
  });

  it("keeps the existing no-provider and single sign-on discoveries", async () => {
    const getProviderLoginUrl = vi.fn(async () => null);

    await expect(resolveExistingAccountDiscovery(lookup, getProviderLoginUrl)).resolves.toEqual({
      kind: "no-password",
      email: "person@example.com",
    });
    await expect(
      resolveExistingAccountDiscovery(
        {
          ...lookup,
          ssoConfigJson: "https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize",
        },
        getProviderLoginUrl,
      ),
    ).resolves.toMatchObject({ kind: "redirect" });
  });
});
