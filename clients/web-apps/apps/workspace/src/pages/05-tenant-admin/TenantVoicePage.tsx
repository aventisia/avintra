import { Skeleton } from "@avplatform/ui";
import { useDocumentTitle } from "@avplatform/ui/hooks";
import { Suspense, lazy } from "react";

const VoiceSettings = lazy(() =>
  import("@/features/05-tenant-admin/tenant-voice-settings").then((module) => ({
    default: module.VoiceSettings,
  })),
);

/**
 * Renders the Voice page under Tenant Admin.
 * @returns JSX element representing the Voice page.
 */
export const TenantVoicePage = () => {
  useDocumentTitle("Voice");

  return (
    <Suspense fallback={<Skeleton className="h-72 w-full rounded-md" />}>
      <VoiceSettings />
    </Suspense>
  );
};
