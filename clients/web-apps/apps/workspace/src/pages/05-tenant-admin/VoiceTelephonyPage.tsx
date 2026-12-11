import { TableCNSkeleton } from "@avplatform/ui/table-cn";
import { Suspense, lazy } from "react";

const VoiceTelephony = lazy(() =>
  import("@/features/05-tenant-admin/voice-telephony").then((module) => ({
    default: module.VoiceTelephony,
  })),
);

/**
 * Renders the tenant telephony and voice channel page.
 */
export const VoiceTelephonyPage = () => (
  <Suspense fallback={<TableCNSkeleton />}>
    <VoiceTelephony />
  </Suspense>
);
