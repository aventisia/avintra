type AccountDiscovery =
  | { kind: "redirect"; email: string; url: string }
  | { kind: "password"; email: string }
  | { kind: "no-password"; email: string }
  | { kind: "social-only"; email: string; provider: string }
  | { kind: "new"; email: string };

type AccountLookup = {
  userName: string;
  ssoConfigJson: string | null | undefined;
  socialLoginProvider: string | null;
  hasPassword: boolean;
};

/** Checks that an SSO configuration URL points at Microsoft's sign-in host. */
const isMicrosoftLoginUrl = (url: string) => {
  try {
    const { protocol, hostname } = new URL(url);

    return (
      protocol === "https:" &&
      (hostname === "login.microsoftonline.com" || hostname.endsWith(".microsoftonline.com"))
    );
  } catch {
    return false;
  }
};

/** Decides which sign-in step an existing email continues to. */
const resolveExistingAccountDiscovery = async (
  { userName, ssoConfigJson, socialLoginProvider, hasPassword }: AccountLookup,
  getProviderLoginUrl: (provider: string) => Promise<string | null>,
): Promise<AccountDiscovery> => {
  if (ssoConfigJson && isMicrosoftLoginUrl(ssoConfigJson)) {
    return { kind: "redirect", email: userName, url: ssoConfigJson };
  }

  if (socialLoginProvider) {
    if (!hasPassword) {
      return { kind: "social-only", email: userName, provider: socialLoginProvider };
    }

    const providerLoginUrl = await getProviderLoginUrl(socialLoginProvider);
    return providerLoginUrl
      ? { kind: "redirect", email: userName, url: providerLoginUrl }
      : { kind: "password", email: userName };
  }

  return hasPassword
    ? { kind: "password", email: userName }
    : { kind: "no-password", email: userName };
};

export { isMicrosoftLoginUrl, resolveExistingAccountDiscovery, type AccountDiscovery };
