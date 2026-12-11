import { useDocumentTitle } from "@avplatform/ui/hooks";

import { PhoneNumbersSection } from "./components/PhoneNumbersSection";
import { TelephonySettingsSection } from "./components/TelephonySettingsSection";
import { VoiceWidgetSection } from "./components/VoiceWidgetSection";

/**
 * Tenant channel management for phone numbers and the embedded voice widget.
 */
export const VoiceTelephony = () => {
  useDocumentTitle("Telephony");

  return (
    <div className="space-y-4 py-4">
      <div>
        <h1 className="text-lg font-medium text-ink">Telephony &amp; voice channels</h1>
        <p className="text-body-sm text-muted-foreground">
          Configure Twilio once for the tenant, then connect phone numbers and website widgets to
          published VoiceAgents.
        </p>
      </div>

      <TelephonySettingsSection />
      <PhoneNumbersSection />
      <VoiceWidgetSection />
    </div>
  );
};
