import type { TelephonyProviderSlug } from "./telephony-provider-definitions.constant";

export const TELEPHONY_ROUTE = "/tenant/telephony";

/** The address of one provider's page; the provider is the lowercase provider slug. */
export const getTelephonyProviderRoute = (slug: TelephonyProviderSlug) =>
  `${TELEPHONY_ROUTE}/${slug}`;
