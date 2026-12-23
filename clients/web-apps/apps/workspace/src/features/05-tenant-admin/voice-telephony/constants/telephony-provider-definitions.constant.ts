export type TelephonyProviderSlug = "twilio" | "telnyx" | "plivo" | "exotel";

export type TelephonyProviderSetupId = "twilio";

export type TelephonyProviderDefinition = {
  slug: TelephonyProviderSlug;
  label: string;
  description: string;
  iconPath: string;
};

const DEFAULT_ICON_PATH = "/brand-img/default-provider.svg";

const PROVIDER_SETUPS: Partial<Record<TelephonyProviderSlug, TelephonyProviderSetupId>> = {
  twilio: "twilio",
};

/**
 * Telephony providers shown on the Telephony page, in display order.
 */
export const telephonyProviderDefinitions: TelephonyProviderDefinition[] = [
  {
    slug: "twilio",
    label: "Twilio",
    description: "Power outbound calls, phone numbers, SIP escalation, and voice widgets.",
    iconPath: "/brand-img/twilio.svg",
  },
  {
    slug: "telnyx",
    label: "Telnyx",
    description: "Connect Telnyx phone numbers and voice services to your agents.",
    iconPath: "/brand-img/telnyx.png",
  },
  {
    slug: "plivo",
    label: "Plivo",
    description: "Connect Plivo phone numbers and voice services to your agents.",
    iconPath: DEFAULT_ICON_PATH,
  },
  {
    slug: "exotel",
    label: "Exotel",
    description: "Connect Exotel phone numbers and voice services to your agents.",
    iconPath: DEFAULT_ICON_PATH,
  },
];

/** Returns the setup page identifier for a provider, or undefined when it has no setup page yet. */
export const getTelephonyProviderSetup = (
  slug: TelephonyProviderSlug,
): TelephonyProviderSetupId | undefined => PROVIDER_SETUPS[slug];

/** Finds the provider definition for an address segment, ignoring case. */
export const findTelephonyProviderDefinition = (segment?: string) =>
  segment
    ? telephonyProviderDefinitions.find(
        (provider) => provider.slug.toLowerCase() === segment.toLowerCase(),
      )
    : undefined;
