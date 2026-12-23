import { useDocumentTitle } from "@avplatform/ui/hooks";

import { TelephonyProviders } from "./components/TelephonyProviders";
import { VoiceWidgetSection } from "./components/VoiceWidgetSection";

/**
 * Tenant Admin > Telephony: provider cards that open each provider's configuration page, followed
 * by the embedded voice widget setup.
 */
export const VoiceTelephony = () => {
  useDocumentTitle("Telephony");

  return (
    <div className="space-y-6 pb-6 pt-[17px]">
      <TelephonyProviders />
      <VoiceWidgetSection />
    </div>
  );
};
