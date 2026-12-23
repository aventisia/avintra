import { EmptyState } from "@avplatform/ui";
import { ClockIcon } from "@phosphor-icons/react";

import type { TelephonyProviderDefinition } from "../constants";

/** The state shown on a telephony provider page whose integration is not available yet. */
export const TelephonyProviderComingSoon = ({
  provider,
}: {
  provider: TelephonyProviderDefinition;
}) => (
  <EmptyState
    Icon={ClockIcon}
    primaryMessage={`${provider.label} is coming soon`}
    secondaryMessage={`${provider.label} is not available yet. Twilio is ready to configure today.`}
    className="h-52 rounded-lg border border-line bg-surface"
  />
);
